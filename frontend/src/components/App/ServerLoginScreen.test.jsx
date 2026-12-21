import { screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';

import ServerLoginScreen from './ServerLoginScreen';
import { renderWithProviders } from '../../test/renderWithProviders';

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('ServerLoginScreen', () => {
  it('lets the first administrator reveal and hide both password fields', async () => {
    const user = userEvent.setup();

    renderWithProviders(
      <ServerLoginScreen
        auth={{ configured: true, bootstrap_required: true }}
      />
    );

    const serverPassword = screen.getByLabelText('Current server password');
    await user.type(serverPassword, 'bootstrap-secret');
    expect(serverPassword).toHaveAttribute('type', 'password');
    await user.click(screen.getByRole('button', { name: 'Show current server password' }));
    expect(serverPassword).toHaveAttribute('type', 'text');
    expect(serverPassword).toHaveValue('bootstrap-secret');
    await user.click(screen.getByRole('button', { name: 'Hide current server password' }));
    expect(serverPassword).toHaveAttribute('type', 'password');

    const email = screen.getByLabelText(
      'Administrator email',
      { exact: false, selector: 'input' }
    );
    await user.type(email, 'admin@example.com');
    expect(email).toHaveValue('admin@example.com');
    expect(window.getComputedStyle(email).color).toBe('rgb(248, 250, 252)');

    const accountPassword = screen.getByLabelText(
      'New account password',
      { exact: false, selector: 'input' }
    );
    await user.type(accountPassword, 'new-account-password');
    await user.click(screen.getByRole('button', { name: 'Show new account password' }));
    expect(accountPassword).toHaveAttribute('type', 'text');
    expect(accountPassword).toHaveValue('new-account-password');
  });

  it('keeps the entered password when login fails', async () => {
    const user = userEvent.setup();
    const onLogin = vi.fn().mockRejectedValue(new Error('Invalid password'));

    renderWithProviders(
      <ServerLoginScreen
        auth={{ configured: true }}
        onLogin={onLogin}
      />
    );

    await user.type(screen.getByLabelText('Email', { exact: false }), 'user@example.com');
    const passwordInput = screen.getByLabelText(
      'Password',
      { exact: false, selector: 'input' }
    );
    await user.type(passwordInput, 'wrong-pass');
    await user.type(
      screen.getByLabelText('Authenticator or recovery code', { exact: false }),
      '123456'
    );
    await user.click(screen.getByRole('button', { name: 'Sign in' }));

    expect(onLogin).toHaveBeenCalledWith({
      email: 'user@example.com',
      password: 'wrong-pass',
      mfa_code: '123456',
    });
    expect(passwordInput).toHaveValue('wrong-pass');
  });

  it('renders a QR code from the authenticator enrollment URI', async () => {
    const user = userEvent.setup();
    const onBootstrapAdmin = vi.fn().mockResolvedValue({
      email: 'admin@example.com',
      secret: 'JBSWY3DPEHPK3PXP',
      otpauth_uri: 'otpauth://totp/Stock%20Scanner:admin%40example.com?secret=JBSWY3DPEHPK3PXP&issuer=Stock%20Scanner',
      enrollment_token: 'enrollment-token',
    });

    renderWithProviders(
      <ServerLoginScreen
        auth={{ configured: true, bootstrap_required: true }}
        onBootstrapAdmin={onBootstrapAdmin}
      />
    );

    await user.type(screen.getByLabelText('Current server password'), 'bootstrap-secret');
    await user.type(
      screen.getByLabelText('Administrator email', { exact: false, selector: 'input' }),
      'admin@example.com'
    );
    await user.type(
      screen.getByLabelText('New account password', { exact: false, selector: 'input' }),
      'new-account-password'
    );
    await user.click(screen.getByRole('button', { name: 'Create administrator' }));

    const qrCode = await screen.findByRole('img', { name: 'Authenticator setup QR code' });
    await waitFor(() => expect(qrCode.querySelector('svg')).toBeInTheDocument());
    expect(screen.getByLabelText('Authenticator setup key')).toHaveValue('JBSWY3DPEHPK3PXP');
    expect(onBootstrapAdmin).toHaveBeenCalledWith({
      server_password: 'bootstrap-secret',
      email: 'admin@example.com',
      password: 'new-account-password',
    });
  });

  it('downloads recovery codes without leaving the recovery screen', async () => {
    const user = userEvent.setup();
    const createObjectURL = vi.fn(() => 'blob:recovery-codes');
    const revokeObjectURL = vi.fn();
    const anchorClick = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {});
    const onCompleteMfaEnrollment = vi.fn().mockResolvedValue({
      recovery_codes: ['ABCD-EFGH', 'JKLM-NPQR'],
    });
    const onAuthReady = vi.fn();
    vi.stubGlobal('URL', { createObjectURL, revokeObjectURL });

    renderWithProviders(
      <ServerLoginScreen
        auth={{ configured: true, bootstrap_required: true }}
        onBootstrapAdmin={vi.fn().mockResolvedValue({
          email: 'admin@example.com',
          enrollment_token: 'enrollment-token',
        })}
        onCompleteMfaEnrollment={onCompleteMfaEnrollment}
        onAuthReady={onAuthReady}
      />
    );

    await user.type(screen.getByLabelText('Current server password'), 'bootstrap-secret');
    await user.type(
      screen.getByLabelText('Administrator email', { exact: false, selector: 'input' }),
      'admin@example.com'
    );
    await user.type(
      screen.getByLabelText('New account password', { exact: false, selector: 'input' }),
      'new-account-password'
    );
    await user.click(screen.getByRole('button', { name: 'Create administrator' }));
    await user.type(screen.getByLabelText('6-digit authenticator code', { exact: false }), '123456');
    await user.click(screen.getByRole('button', { name: 'Enable MFA' }));

    expect(await screen.findByText('ABCD-EFGH')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Download recovery codes' }));

    expect(createObjectURL).toHaveBeenCalledOnce();
    expect(await createObjectURL.mock.calls[0][0].text()).toContain('ABCD-EFGH');
    expect(anchorClick).toHaveBeenCalledOnce();
    expect(onAuthReady).not.toHaveBeenCalled();
    expect(screen.getByText('ABCD-EFGH')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'I saved my recovery codes' })).toBeInTheDocument();
  });
});
