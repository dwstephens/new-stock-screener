import { lazy, Suspense, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import {
  Alert,
  Box,
  Button,
  Checkbox,
  CircularProgress,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  FormControlLabel,
  Paper,
  Stack,
  Tab,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  Tabs,
  TextField,
  Typography,
} from '@mui/material';
import AddToWatchlistMenu from '../components/common/AddToWatchlistMenu';
import {
  closeTamrinTrade,
  createTamrinTrade,
  getTamrinCandidates,
  getTamrinPositionSize,
  getTamrinTrades,
} from '../api/tamrinTrading';
import { getErrorMessage } from '../utils/errorMessage';

const WatchlistChartModal = lazy(() => import('../components/MarketScan/WatchlistChartModal'));

const money = (value) => (value == null ? '—' : `$${Number(value).toFixed(2)}`);
const dateToday = () => {
  const today = new Date();
  return [
    today.getFullYear(),
    String(today.getMonth() + 1).padStart(2, '0'),
    String(today.getDate()).padStart(2, '0'),
  ].join('-');
};
const positiveNumber = (value) => Number.isFinite(Number(value)) && Number(value) > 0;

function TamrinTradingPage() {
  const queryClient = useQueryClient();
  const [tab, setTab] = useState(0);
  const [selectedCandidate, setSelectedCandidate] = useState(null);
  const [tradeForm, setTradeForm] = useState(null);
  const [manualReviewConfirmed, setManualReviewConfirmed] = useState(false);
  const [selectedTrade, setSelectedTrade] = useState(null);
  const [chartSelection, setChartSelection] = useState(null);
  const [closeForm, setCloseForm] = useState({ exit_date: dateToday(), exit_price: '', exit_reason: '' });

  const candidatesQuery = useQuery({
    queryKey: ['tamrinCandidates'],
    queryFn: getTamrinCandidates,
    staleTime: 60_000,
  });
  const openTradesQuery = useQuery({
    queryKey: ['tamrinTrades', 'open'],
    queryFn: () => getTamrinTrades('open'),
    staleTime: 60_000,
  });
  const closedTradesQuery = useQuery({
    queryKey: ['tamrinTrades', 'closed'],
    queryFn: () => getTamrinTrades('closed'),
    staleTime: 60_000,
  });
  const positionSizeQuery = useQuery({
    queryKey: ['tamrinPositionSize', tradeForm?.account_equity, tradeForm?.entry_price, tradeForm?.entry_atr14],
    queryFn: () => getTamrinPositionSize({
      account_equity: Number(tradeForm.account_equity),
      entry_price: Number(tradeForm.entry_price),
      atr14: Number(tradeForm.entry_atr14),
    }),
    enabled: Boolean(
      tradeForm
      && positiveNumber(tradeForm.account_equity)
      && positiveNumber(tradeForm.entry_price)
      && positiveNumber(tradeForm.entry_atr14),
    ),
  });

  const createMutation = useMutation({
    mutationFn: createTamrinTrade,
    onSuccess: async () => {
      setTradeForm(null);
      setSelectedCandidate(null);
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ['tamrinTrades'] }),
        queryClient.invalidateQueries({ queryKey: ['tamrinCandidates'] }),
      ]);
    },
  });
  const closeMutation = useMutation({
    mutationFn: ({ id, data }) => closeTamrinTrade(id, data),
    onSuccess: async () => {
      setSelectedTrade(null);
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ['tamrinTrades'] }),
        queryClient.invalidateQueries({ queryKey: ['tamrinCandidates'] }),
      ]);
    },
  });

  const startTrade = (candidate) => {
    setSelectedCandidate(candidate);
    setManualReviewConfirmed(false);
    createMutation.reset();
    setTradeForm({
      symbol: candidate.symbol,
      entry_date: candidate.as_of_date,
      entry_price: String(candidate.close),
      entry_atr14: String(candidate.atr14),
      quantity: '',
      account_equity: '',
      notes: '',
    });
  };

  const submitTrade = (event) => {
    event.preventDefault();
    if (!tradeForm || !manualReviewConfirmed) return;
    createMutation.mutate({
      ...tradeForm,
      entry_price: Number(tradeForm.entry_price),
      entry_atr14: Number(tradeForm.entry_atr14),
      quantity: Number(tradeForm.quantity),
      account_equity: Number(tradeForm.account_equity),
      manual_review_confirmed: true,
      notes: tradeForm.notes.trim() || null,
    });
  };

  const submitClose = (event) => {
    event.preventDefault();
    if (!selectedTrade) return;
    closeMutation.mutate({
      id: selectedTrade.id,
      data: {
        ...closeForm,
        exit_price: Number(closeForm.exit_price),
        exit_reason: closeForm.exit_reason.trim(),
      },
    });
  };

  const candidates = candidatesQuery.data?.candidates ?? [];
  const openTrades = openTradesQuery.data?.trades ?? [];
  const closedTrades = closedTradesQuery.data?.trades ?? [];
  const activeQuery = tab === 0 ? candidatesQuery : tab === 1 ? openTradesQuery : closedTradesQuery;
  const chartSymbols = [...new Set(
    (tab === 0 ? candidates : tab === 1 ? openTrades : closedTrades).map((item) => item.symbol),
  )];
  const openChart = (symbol) => setChartSelection({ symbol, symbols: chartSymbols });

  return (
    <Stack spacing={2}>
      <Paper sx={{ p: 2 }}>
        <Typography variant="h5" sx={{ fontWeight: 700 }}>Tamrin Trading</Typography>
        <Typography variant="body2" color="text.secondary" sx={{ mt: 0.5 }}>
          ASX share setups use cached completed daily bars. Candidates are not buy signals:
          confirm the manual moving-average and chart checklist before recording a trade.
        </Typography>
        {candidatesQuery.data && (
          <Typography variant="caption" color="text.secondary">
            Screened through {candidatesQuery.data.expected_as_of_date}; {candidatesQuery.data.stale_symbols} stale symbols skipped.
          </Typography>
        )}
      </Paper>

      <Paper>
        <Tabs value={tab} onChange={(_, value) => setTab(value)} aria-label="Tamrin trading views">
          <Tab label={`Candidates (${candidates.length})`} />
          <Tab label={`Open trades (${openTrades.length})`} />
          <Tab label={`Journal (${closedTrades.length})`} />
        </Tabs>
        {activeQuery.isLoading ? (
          <Box display="flex" justifyContent="center" py={5}><CircularProgress /></Box>
        ) : activeQuery.error ? (
          <Alert severity="error" sx={{ m: 2 }}>
            {getErrorMessage(activeQuery.error, 'Unable to load Tamrin data')}
          </Alert>
        ) : tab === 0 ? (
          <CandidateTable candidates={candidates} onStartTrade={startTrade} onOpenChart={openChart} />
        ) : tab === 1 ? (
          <OpenTradesTable trades={openTrades} onClose={setSelectedTrade} onOpenChart={openChart} />
        ) : (
          <ClosedTradesTable trades={closedTrades} onOpenChart={openChart} />
        )}
      </Paper>

      <Dialog open={Boolean(tradeForm)} onClose={() => setTradeForm(null)} fullWidth maxWidth="sm">
        <Box component="form" onSubmit={submitTrade}>
          <DialogTitle>Record opened trade{selectedCandidate ? ` — ${selectedCandidate.symbol}` : ''}</DialogTitle>
          <DialogContent>
            <Stack spacing={1.5} sx={{ pt: 1 }}>
              <Alert severity="info">
                This records a trade you have already opened. It does not place orders. The initial stop is entry minus 2 × ATR14.
              </Alert>
              <Stack direction={{ xs: 'column', sm: 'row' }} spacing={1.5}>
                <TextField label="Entry date" type="date" value={tradeForm?.entry_date ?? ''} onChange={(event) => setTradeForm({ ...tradeForm, entry_date: event.target.value })} InputLabelProps={{ shrink: true }} required fullWidth />
                <TextField label="Actual fill price" type="number" inputProps={{ min: '0.01', step: '0.01' }} value={tradeForm?.entry_price ?? ''} onChange={(event) => setTradeForm({ ...tradeForm, entry_price: event.target.value })} required fullWidth />
              </Stack>
              <Stack direction={{ xs: 'column', sm: 'row' }} spacing={1.5}>
                <TextField label="ATR14 at entry" type="number" inputProps={{ min: '0.01', step: '0.01' }} value={tradeForm?.entry_atr14 ?? ''} onChange={(event) => setTradeForm({ ...tradeForm, entry_atr14: event.target.value })} required fullWidth />
                <TextField label="Account equity" type="number" inputProps={{ min: '0.01', step: '0.01' }} value={tradeForm?.account_equity ?? ''} onChange={(event) => setTradeForm({ ...tradeForm, account_equity: event.target.value })} required fullWidth />
                <TextField label="Shares bought" type="number" inputProps={{ min: 1, step: 1 }} value={tradeForm?.quantity ?? ''} onChange={(event) => setTradeForm({ ...tradeForm, quantity: event.target.value })} required fullWidth />
              </Stack>
              {positionSizeQuery.error && (
                <Alert severity="error">
                  {getErrorMessage(positionSizeQuery.error, 'Unable to calculate suggested size')}
                </Alert>
              )}
              {positionSizeQuery.data && (
                <Alert severity="info">
                  Suggested maximum: {positionSizeQuery.data.quantity} shares ({money(positionSizeQuery.data.position_value)}),
                  planned risk {money(positionSizeQuery.data.planned_risk)} of {money(positionSizeQuery.data.risk_budget)}.
                  Confirm your actual quantity; it may differ.
                </Alert>
              )}
              <TextField label="Trade notes" multiline minRows={2} value={tradeForm?.notes ?? ''} onChange={(event) => setTradeForm({ ...tradeForm, notes: event.target.value })} />
              <FormControlLabel
                control={<Checkbox checked={manualReviewConfirmed} onChange={(event) => setManualReviewConfirmed(event.target.checked)} />}
                label="I reviewed the manual moving averages and chart setup."
              />
              {createMutation.error && (
                <Alert severity="error">{getErrorMessage(createMutation.error, 'Unable to save trade')}</Alert>
              )}
            </Stack>
          </DialogContent>
          <DialogActions>
            <Button onClick={() => setTradeForm(null)}>Cancel</Button>
            <Button type="submit" variant="contained" disabled={!manualReviewConfirmed || createMutation.isPending}>
              {createMutation.isPending ? 'Saving…' : 'Record trade'}
            </Button>
          </DialogActions>
        </Box>
      </Dialog>

      <Dialog open={Boolean(selectedTrade)} onClose={() => setSelectedTrade(null)} fullWidth maxWidth="sm">
        <Box component="form" onSubmit={submitClose}>
          <DialogTitle>Close trade{selectedTrade ? ` — ${selectedTrade.symbol}` : ''}</DialogTitle>
          <DialogContent>
            <Stack spacing={1.5} sx={{ pt: 1 }}>
              <TextField label="Exit date" type="date" value={closeForm.exit_date} onChange={(event) => setCloseForm({ ...closeForm, exit_date: event.target.value })} InputLabelProps={{ shrink: true }} required />
              <TextField label="Exit price" type="number" inputProps={{ min: '0.01', step: '0.01' }} value={closeForm.exit_price} onChange={(event) => setCloseForm({ ...closeForm, exit_price: event.target.value })} required />
              <TextField label="Exit reason" multiline minRows={2} value={closeForm.exit_reason} onChange={(event) => setCloseForm({ ...closeForm, exit_reason: event.target.value })} required />
              {closeMutation.error && (
                <Alert severity="error">{getErrorMessage(closeMutation.error, 'Unable to close trade')}</Alert>
              )}
            </Stack>
          </DialogContent>
          <DialogActions>
            <Button onClick={() => setSelectedTrade(null)}>Cancel</Button>
            <Button type="submit" color="primary" variant="contained" disabled={closeMutation.isPending}>
              {closeMutation.isPending ? 'Saving…' : 'Save exit'}
            </Button>
          </DialogActions>
        </Box>
      </Dialog>

      {chartSelection && (
        <Suspense fallback={null}>
          <WatchlistChartModal
            open
            onClose={() => setChartSelection(null)}
            initialSymbol={chartSelection.symbol}
            symbols={chartSelection.symbols}
          />
        </Suspense>
      )}
    </Stack>
  );
}

function CandidateTable({ candidates, onStartTrade, onOpenChart }) {
  if (candidates.length === 0) {
    return <Typography color="text.secondary" sx={{ p: 2 }}>No qualifying candidates with fresh cached data.</Typography>;
  }
  return (
    <TableContainer>
      <Table size="small">
        <TableHead><TableRow>
          <TableCell>Symbol</TableCell><TableCell>Close</TableCell><TableCell>SMA21</TableCell>
          <TableCell>SMA150</TableCell><TableCell>ATR14</TableCell><TableCell>Volume check</TableCell>
          <TableCell>Entry readiness</TableCell><TableCell>Other checks</TableCell>
          <TableCell>Watchlist</TableCell><TableCell />
        </TableRow></TableHead>
        <TableBody>
          {candidates.map((candidate) => (
            <TableRow key={candidate.symbol}>
              <TableCell>
                <ChartSymbolButton symbol={candidate.symbol} onOpenChart={onOpenChart} />
                {candidate.name && <Typography variant="caption" color="text.secondary">{candidate.name}</Typography>}
              </TableCell>
              <TableCell>{money(candidate.close)}</TableCell>
              <TableCell>{money(candidate.sma21)}{candidate.crossed_above_sma21 ? ' ↑' : ''}</TableCell>
              <TableCell>{money(candidate.sma150)}</TableCell>
              <TableCell>{money(candidate.atr14)}</TableCell>
              <TableCell>
                {candidate.volume_confirmed ? 'Confirmed' : 'Not confirmed'}
                {candidate.up_down_volume_ratio_10d != null && (
                  <Typography variant="caption" display="block" color="text.secondary">
                    Up/down: {candidate.up_down_volume_ratio_10d.toFixed(2)}
                  </Typography>
                )}
              </TableCell>
              <TableCell>{candidate.volume_confirmed ? 'Ready to consider' : 'Waiting for volume'}</TableCell>
              <TableCell>
                <Typography variant="caption" display="block">
                  OBV: {candidate.obv_above_ema13 && candidate.obv_oscillator_positive ? 'positive' : 'check'}
                </Typography>
                <Typography variant="caption" display="block">
                  MACD: {candidate.macd_price_aligned ? 'aligned' : 'not aligned'}
                  {candidate.adx14 != null ? ` · ADX ${candidate.adx14.toFixed(1)}` : ''}
                </Typography>
              </TableCell>
              <TableCell><AddToWatchlistMenu symbols={candidate.symbol} /></TableCell>
              <TableCell>
                <Button size="small" onClick={() => onStartTrade(candidate)}>Log opened trade</Button>
              </TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </TableContainer>
  );
}

function OpenTradesTable({ trades, onClose, onOpenChart }) {
  if (trades.length === 0) return <Typography color="text.secondary" sx={{ p: 2 }}>No open trades recorded.</Typography>;
  return (
    <TableContainer>
      <Table size="small">
        <TableHead><TableRow>
          <TableCell>Symbol</TableCell><TableCell>Entry</TableCell><TableCell>Latest close</TableCell>
          <TableCell>Stop</TableCell><TableCell>Stage</TableCell><TableCell>Risk check</TableCell><TableCell>Sessions</TableCell>
          <TableCell>Review / breach</TableCell><TableCell />
        </TableRow></TableHead>
        <TableBody>
          {trades.map((trade) => (
            <TableRow key={trade.id}>
              <TableCell><ChartSymbolButton symbol={trade.symbol} onOpenChart={onOpenChart} /></TableCell>
              <TableCell>{money(trade.entry_price)}<Typography variant="caption" display="block">{trade.entry_date}</Typography></TableCell>
              <TableCell>{trade.current_data_fresh ? money(trade.current_price) : `${money(trade.current_price)} (stale)`}</TableCell>
              <TableCell>{money(trade.current_stop)}</TableCell>
              <TableCell>{trade.stop_stage}</TableCell>
              <TableCell>{trade.risk_limit_breached ? 'Limit exceeded' : 'Within limits'}</TableCell>
              <TableCell>{trade.sessions_held ?? '—'}</TableCell>
              <TableCell>
                {trade.stop_breached_on_close && <Typography color="error.main">Close below stop</Typography>}
                {trade.review_after_15_sessions && <Typography color="warning.main">15-session review</Typography>}
                {!trade.stop_breached_on_close && !trade.review_after_15_sessions && '—'}
              </TableCell>
              <TableCell><Button size="small" onClick={() => onClose(trade)}>Close</Button></TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </TableContainer>
  );
}

function ClosedTradesTable({ trades, onOpenChart }) {
  if (trades.length === 0) return <Typography color="text.secondary" sx={{ p: 2 }}>No closed trades in the journal.</Typography>;
  return (
    <TableContainer>
      <Table size="small">
        <TableHead><TableRow>
          <TableCell>Symbol</TableCell><TableCell>Entry</TableCell><TableCell>Exit</TableCell>
          <TableCell>Shares</TableCell><TableCell>Realized P/L</TableCell><TableCell>Exit reason</TableCell>
        </TableRow></TableHead>
        <TableBody>
          {trades.map((trade) => (
            <TableRow key={trade.id}>
              <TableCell><ChartSymbolButton symbol={trade.symbol} onOpenChart={onOpenChart} /></TableCell>
              <TableCell>{money(trade.entry_price)}<Typography variant="caption" display="block">{trade.entry_date}</Typography></TableCell>
              <TableCell>{money(trade.exit_price)}<Typography variant="caption" display="block">{trade.exit_date}</Typography></TableCell>
              <TableCell>{trade.quantity}</TableCell>
              <TableCell>{money((trade.exit_price - trade.entry_price) * trade.quantity)}</TableCell>
              <TableCell>{trade.exit_reason}</TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </TableContainer>
  );
}

function ChartSymbolButton({ symbol, onOpenChart }) {
  return (
    <Button
      size="small"
      aria-label={`Open ${symbol} chart`}
      onClick={() => onOpenChart(symbol)}
      sx={{ minWidth: 0, p: 0, fontWeight: 700, textTransform: 'none' }}
    >
      {symbol}
    </Button>
  );
}

export default TamrinTradingPage;
