import { useState } from 'react';
import {
  Alert,
  Box,
  Button,
  CircularProgress,
  InputAdornment,
  Paper,
  Stack,
  TextField,
  Typography,
} from '@mui/material';
import { QRCodeSVG } from 'qrcode.react';

function passwordVisibilityAdornment(label, visible, onToggle) {
  return (
    <InputAdornment position="end">
      <Button
        aria-label={`${visible ? 'Hide' : 'Show'} ${label.toLowerCase()}`}
        type="button"
        onClick={onToggle}
        onMouseDown={(event) => event.preventDefault()}
        size="small"
        sx={{
          minWidth: 44,
          px: 1,
          color: 'rgba(226, 232, 240, 0.9)',
          '&:hover': { color: '#fff' },
        }}
      >
        {visible ? 'Hide' : 'Show'}
      </Button>
    </InputAdornment>
  );
}

function ServerLoginScreen({
  auth,
  isLoggingIn = false,
  loginError = null,
  onLogin,
  onBootstrapAdmin,
  onAcceptInvitation,
  onCompleteMfaEnrollment,
  onMfaEnrollmentStarted,
  onAuthReady,
}) {
  const [phase, setPhase] = useState(auth?.bootstrap_required ? 'bootstrap' : 'login');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [serverPassword, setServerPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [showServerPassword, setShowServerPassword] = useState(false);
  const [mfaCode, setMfaCode] = useState('');
  const [invitationToken, setInvitationToken] = useState(
    () => new URLSearchParams(window.location.search).get('invite') || ''
  );
  const [enrollment, setEnrollment] = useState(null);
  const [recoveryCodes, setRecoveryCodes] = useState([]);
  const [error, setError] = useState(null);

  const handleSubmit = async (event) => {
    event.preventDefault();
    setError(null);
    try {
      if (phase === 'bootstrap') {
        const result = await onBootstrapAdmin({
          server_password: serverPassword,
          email,
          password,
        });
        setEnrollment(result);
        setPhase('enroll');
      } else if (phase === 'invitation') {
        const result = await onAcceptInvitation({
          token: invitationToken,
          password,
        });
        setEmail(result.email);
        setEnrollment(result);
        setPhase('enroll');
      } else if (phase === 'enroll') {
        onMfaEnrollmentStarted?.();
        const result = await onCompleteMfaEnrollment({
          enrollment_token: enrollment.enrollment_token,
          code: mfaCode,
        });
        setRecoveryCodes(result.recovery_codes || []);
        setMfaCode('');
        setPhase('recovery');
      } else if (phase === 'login') {
        await onLogin({ email, password, mfa_code: mfaCode });
        setPassword('');
        setMfaCode('');
      }
    } catch (submitError) {
      setError(
        submitError?.response?.data?.detail
        || submitError?.message
        || 'Unable to continue. Please try again.'
      );
    }
  };

  const handleContinue = () => {
    setRecoveryCodes([]);
    setEnrollment(null);
    onAuthReady?.();
  };

  const handleDownloadRecoveryCodes = () => {
    const contents = [
      'Stock Scanner recovery codes',
      'Each code can be used once. Keep these codes private.',
      '',
      ...recoveryCodes,
      '',
    ].join('\n');
    const downloadUrl = URL.createObjectURL(
      new Blob([contents], { type: 'text/plain;charset=utf-8' })
    );
    const link = document.createElement('a');
    link.href = downloadUrl;
    link.download = 'stock-scanner-recovery-codes.txt';
    document.body.appendChild(link);
    link.click();
    link.remove();
    window.setTimeout(() => URL.revokeObjectURL(downloadUrl), 1000);
  };

  const title = phase === 'bootstrap'
    ? 'Create administrator account'
    : phase === 'invitation'
      ? 'Accept your invitation'
      : phase === 'enroll'
        ? 'Set up authenticator MFA'
        : phase === 'recovery'
          ? 'Save your recovery codes'
          : 'Sign in to Stock Scanner';

  return (
    <Box
      sx={{
        minHeight: '100vh',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        px: 2,
        py: 4,
        background:
          'radial-gradient(circle at top, rgba(25,118,210,0.18), transparent 42%), linear-gradient(180deg, #0d1726 0%, #10151c 100%)',
      }}
    >
      <Paper
        elevation={8}
        sx={{
          width: '100%',
          maxWidth: 460,
          p: 4,
          borderRadius: 3,
          backgroundColor: 'rgba(15, 23, 42, 0.94)',
          color: '#f8fafc',
        }}
      >
        <Stack
          spacing={2.5}
          component="form"
          onSubmit={handleSubmit}
          sx={{ '& .MuiInputBase-input': { color: '#f8fafc' } }}
        >
          <Box>
            <Typography variant="overline" sx={{ letterSpacing: 2, color: 'rgba(148, 163, 184, 0.9)' }}>
              Secure Access
            </Typography>
            <Typography variant="h5" sx={{ fontWeight: 700, mt: 0.5 }}>
              {title}
            </Typography>
            <Typography variant="body2" sx={{ color: 'rgba(226, 232, 240, 0.85)', mt: 1 }}>
              {phase === 'bootstrap'
                ? 'Use the current server password once to create the first administrator. An authenticator app is required.'
                : phase === 'invitation'
                  ? 'Create a password for your invited account, then set up an authenticator app.'
                  : phase === 'enroll'
                    ? `Add ${enrollment?.email} to an authenticator app using this setup key.`
                    : phase === 'recovery'
                      ? 'Each recovery code works once. Store them somewhere safe; they will not be shown again.'
                      : 'Sign in with your account password and current authenticator code.'}
            </Typography>
          </Box>

          {!auth?.configured && phase !== 'recovery' && (
            <Alert severity="warning">
              {auth?.message || 'Server authentication is required but not configured.'}
            </Alert>
          )}

          {(error || loginError) && phase !== 'recovery' && (
            <Alert severity="error">{error || loginError}</Alert>
          )}

          {phase === 'bootstrap' && (
            <>
              <TextField
                label="Current server password"
                type={showServerPassword ? 'text' : 'password'}
                value={serverPassword}
                onChange={(event) => setServerPassword(event.target.value)}
                disabled={isLoggingIn || !auth?.configured}
                autoComplete="current-password"
                InputProps={{
                  endAdornment: passwordVisibilityAdornment(
                    'current server password',
                    showServerPassword,
                    () => setShowServerPassword((visible) => !visible)
                  ),
                }}
                fullWidth
              />
              <TextField
                label="Administrator email"
                type="email"
                value={email}
                onChange={(event) => setEmail(event.target.value)}
                disabled={isLoggingIn || !auth?.configured}
                autoComplete="email"
                fullWidth
                required
              />
              <TextField
                label="New account password"
                type={showPassword ? 'text' : 'password'}
                value={password}
                onChange={(event) => setPassword(event.target.value)}
                disabled={isLoggingIn || !auth?.configured}
                autoComplete="new-password"
                helperText="Use at least 12 characters."
                InputProps={{
                  endAdornment: passwordVisibilityAdornment(
                    'new account password',
                    showPassword,
                    () => setShowPassword((visible) => !visible)
                  ),
                }}
                fullWidth
                required
              />
            </>
          )}

          {phase === 'invitation' && (
            <>
              <TextField
                label="Invitation code"
                value={invitationToken}
                onChange={(event) => setInvitationToken(event.target.value)}
                disabled={isLoggingIn}
                fullWidth
                required
              />
              <TextField
                label="New account password"
                type={showPassword ? 'text' : 'password'}
                value={password}
                onChange={(event) => setPassword(event.target.value)}
                disabled={isLoggingIn}
                autoComplete="new-password"
                helperText="Use at least 12 characters."
                InputProps={{
                  endAdornment: passwordVisibilityAdornment(
                    'new account password',
                    showPassword,
                    () => setShowPassword((visible) => !visible)
                  ),
                }}
                fullWidth
                required
              />
            </>
          )}

          {phase === 'login' && (
            <>
              <TextField
                label="Email"
                type="email"
                value={email}
                onChange={(event) => setEmail(event.target.value)}
                disabled={isLoggingIn || !auth?.configured}
                autoComplete="username"
                fullWidth
                required
              />
              <TextField
                label="Password"
                type={showPassword ? 'text' : 'password'}
                value={password}
                onChange={(event) => setPassword(event.target.value)}
                disabled={isLoggingIn || !auth?.configured}
                autoComplete="current-password"
                InputProps={{
                  endAdornment: passwordVisibilityAdornment(
                    'password',
                    showPassword,
                    () => setShowPassword((visible) => !visible)
                  ),
                }}
                fullWidth
                required
              />
              <TextField
                label="Authenticator or recovery code"
                value={mfaCode}
                onChange={(event) => setMfaCode(event.target.value)}
                disabled={isLoggingIn || !auth?.configured}
                autoComplete="one-time-code"
                inputProps={{ inputMode: 'numeric' }}
                fullWidth
                required
              />
            </>
          )}

          {phase === 'enroll' && (
            <>
              {enrollment?.otpauth_uri ? (
                <Box
                  role="img"
                  aria-label="Authenticator setup QR code"
                  sx={{
                    display: 'flex',
                    justifyContent: 'center',
                    width: 'fit-content',
                    mx: 'auto',
                    p: 2,
                    borderRadius: 2,
                    backgroundColor: '#fff',
                  }}
                >
                  <QRCodeSVG
                    value={enrollment.otpauth_uri}
                    size={220}
                    level="M"
                    marginSize={4}
                  />
                </Box>
              ) : (
                <Alert severity="warning">
                  The QR code is unavailable. Enter the setup key manually.
                </Alert>
              )}
              <Typography variant="body2" sx={{ textAlign: 'center' }}>
                Scan with your authenticator app, or enter the setup key manually.
              </Typography>
              <TextField
                label="Authenticator setup key"
                value={enrollment?.secret || ''}
                InputProps={{ readOnly: true }}
                fullWidth
              />
              <TextField
                label="6-digit authenticator code"
                value={mfaCode}
                onChange={(event) => setMfaCode(event.target.value)}
                disabled={isLoggingIn}
                autoComplete="one-time-code"
                inputProps={{ inputMode: 'numeric', maxLength: 6 }}
                fullWidth
                required
              />
            </>
          )}

          {phase === 'recovery' && (
            <>
              <Alert severity="warning">
                Save these codes now. They cannot be recovered after leaving this screen.
              </Alert>
              <Box
                component="ul"
                aria-label="Recovery codes"
                sx={{
                  display: 'grid',
                  gridTemplateColumns: '1fr 1fr',
                  gap: 1,
                  fontFamily: 'monospace',
                  color: '#f8fafc',
                }}
              >
                {recoveryCodes.map((code) => <li key={code}>{code}</li>)}
              </Box>
              <Button
                type="button"
                variant="outlined"
                onClick={handleDownloadRecoveryCodes}
                sx={{ minHeight: 44, fontWeight: 700 }}
              >
                Download recovery codes
              </Button>
              <Button
                type="button"
                variant="contained"
                onClick={handleContinue}
                sx={{ minHeight: 44, fontWeight: 700 }}
              >
                I saved my recovery codes
              </Button>
            </>
          )}

          {phase !== 'recovery' && (
            <Button
              type="submit"
              variant="contained"
              disabled={
                isLoggingIn
                || !auth?.configured
                || (phase === 'login' && (!email || !password || !mfaCode))
                || (phase === 'bootstrap' && (!serverPassword || !email || !password))
                || (phase === 'invitation' && (!invitationToken || !password))
                || (phase === 'enroll' && !mfaCode)
              }
              sx={{ minHeight: 44, fontWeight: 700 }}
            >
              {isLoggingIn
                ? <CircularProgress size={20} color="inherit" />
                : phase === 'bootstrap'
                  ? 'Create administrator'
                  : phase === 'invitation'
                    ? 'Continue'
                    : phase === 'enroll'
                      ? 'Enable MFA'
                      : 'Sign in'}
            </Button>
          )}

          {!auth?.bootstrap_required && phase === 'login' && (
            <Button
              type="button"
              onClick={() => {
                setError(null);
                setPhase('invitation');
              }}
              sx={{ color: 'rgba(226, 232, 240, 0.9)' }}
            >
              Accept an invitation
            </Button>
          )}

          {phase === 'invitation' && (
            <Button
              type="button"
              onClick={() => {
                setError(null);
                setPhase('login');
              }}
              sx={{ color: 'rgba(226, 232, 240, 0.9)' }}
            >
              Back to sign in
            </Button>
          )}
        </Stack>
      </Paper>
    </Box>
  );
}

export default ServerLoginScreen;
