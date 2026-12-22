import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { renderWithProviders } from '../test/renderWithProviders';
import TamrinTradingPage from './TamrinTradingPage';

const getTamrinCandidates = vi.fn();
const getTamrinTrades = vi.fn();
const getTamrinPositionSize = vi.fn();
const createTamrinTrade = vi.fn();
const closeTamrinTrade = vi.fn();

vi.mock('../api/tamrinTrading', () => ({
  getTamrinCandidates: (...args) => getTamrinCandidates(...args),
  getTamrinTrades: (...args) => getTamrinTrades(...args),
  getTamrinPositionSize: (...args) => getTamrinPositionSize(...args),
  createTamrinTrade: (...args) => createTamrinTrade(...args),
  closeTamrinTrade: (...args) => closeTamrinTrade(...args),
}));

vi.mock('../components/common/AddToWatchlistMenu', () => ({
  default: ({ symbols }) => <button type="button">Add {symbols} to watchlist</button>,
}));

vi.mock('../components/MarketScan/WatchlistChartModal', () => ({
  default: ({ initialSymbol, symbols }) => (
    <div role="dialog" aria-label={`Chart for ${initialSymbol}`} data-symbols={symbols.join(',')} />
  ),
}));

const candidate = {
  symbol: 'BHP.AX',
  name: 'BHP Group',
  as_of_date: '2026-04-17',
  close: 40,
  sma21: 39,
  sma150: 35,
  crossed_above_sma21: true,
  atr14: 2,
  volume: 1000,
  volume_sma5: 900,
  volume_sma50: 800,
  up_down_volume_ratio_10d: 1.4,
  volume_confirmed: true,
  obv_above_ema13: true,
  obv_oscillator_positive: true,
  macd_price_aligned: true,
  adx14: 25,
};

describe('TamrinTradingPage', () => {
  beforeEach(() => {
    getTamrinCandidates.mockReset().mockResolvedValue({
      expected_as_of_date: '2026-04-17',
      candidates: [candidate, { ...candidate, symbol: 'CBA.AX', volume_confirmed: false }],
      scanned_symbols: 2,
      stale_symbols: 0,
      insufficient_history_symbols: 0,
    });
    getTamrinTrades.mockReset().mockResolvedValue({ trades: [] });
    getTamrinPositionSize.mockReset().mockResolvedValue({
      quantity: 50,
      position_value: 2000,
      planned_risk: 200,
      risk_budget: 200,
      max_position_value: 2000,
      risk_per_share: 4,
      initial_stop: 36,
    });
    createTamrinTrade.mockReset().mockResolvedValue({ id: 1 });
    closeTamrinTrade.mockReset();
  });

  it('keeps weak-volume candidates visible and distinguishes entry readiness from trade logging', async () => {
    renderWithProviders(<TamrinTradingPage />);

    expect(await screen.findByText('BHP.AX')).toBeInTheDocument();
    expect(screen.getByText('CBA.AX')).toBeInTheDocument();
    const cbaRow = screen.getByText('CBA.AX').closest('tr');
    expect(cbaRow).toHaveTextContent('Waiting for volume');
    expect(screen.getByRole('button', { name: 'Add CBA.AX to watchlist' })).toBeEnabled();
    expect(within(cbaRow).getByRole('button', { name: 'Log opened trade' })).toBeEnabled();
  });

  it('opens the watchlist chart when a candidate symbol is clicked', async () => {
    const user = userEvent.setup();
    renderWithProviders(<TamrinTradingPage />);

    await user.click(await screen.findByRole('button', { name: 'Open BHP.AX chart' }));

    const chart = await screen.findByRole('dialog', { name: 'Chart for BHP.AX' });
    expect(chart).toHaveAttribute('data-symbols', 'BHP.AX,CBA.AX');
  });

  it('requires manual chart review before saving an opened trade', async () => {
    const user = userEvent.setup();
    renderWithProviders(<TamrinTradingPage />);

    const candidateRow = (await screen.findByText('BHP.AX')).closest('tr');
    await user.click(within(candidateRow).getByRole('button', { name: 'Log opened trade' }));
    const dialog = screen.getByRole('dialog');
    const save = within(dialog).getByRole('button', { name: 'Record trade', exact: true });
    expect(save).toBeDisabled();
    await user.type(within(dialog).getByRole('spinbutton', { name: /Account equity/ }), '10000');
    const quantity = within(dialog).getByRole('spinbutton', { name: /Shares bought/ });
    await user.clear(quantity);
    await user.type(quantity, '40');
    await user.click(within(dialog).getByRole('checkbox', { name: /reviewed the manual moving averages/i }));
    expect(save).toBeEnabled();
    await user.click(save);

    await waitFor(() => expect(createTamrinTrade).toHaveBeenCalledOnce());
    expect(createTamrinTrade.mock.calls[0][0]).toMatchObject({
      symbol: 'BHP.AX',
      quantity: 40,
      manual_review_confirmed: true,
    });
  });
});
