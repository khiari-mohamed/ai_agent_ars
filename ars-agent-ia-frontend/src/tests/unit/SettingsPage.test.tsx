import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

const adminApiMock = vi.hoisted(() => ({
  getSettings: vi.fn(),
  setSettings: vi.fn(),
}));

vi.mock('@/lib/api-admin', () => ({ adminApi: adminApiMock }));

import SettingsPage from '@/admin/pages/SettingsPage';
import { useAuthStore } from '@/store/authStore';

const setRole = (role: 'ADMIN' | 'SUPERVISEUR') => {
  useAuthStore.setState({
    user: {
      id: 'user-1',
      email: 'admin@example.test',
      nom: 'Test',
      prenom: 'Admin',
      role,
      token: 'test-token',
    },
    isAuthenticated: true,
  });
};

beforeEach(() => {
  adminApiMock.getSettings.mockResolvedValue({
    darija_script: 'arabizi',
    tunisian_normalizer_enabled: false,
  });
  adminApiMock.setSettings.mockImplementation(async (settings) => settings);
});

afterEach(() => {
  useAuthStore.setState({ user: null, isAuthenticated: false });
  vi.clearAllMocks();
});

describe('SettingsPage response settings', () => {
  it('lets an admin change and save the writing script', async () => {
    setRole('ADMIN');
    const user = userEvent.setup();
    render(<SettingsPage />);

    const select = await screen.findByRole('combobox', {
      name: 'Écriture des réponses en darija',
    });
    expect(select).toHaveValue('arabizi');

    await user.selectOptions(select, 'arabic');
    await user.click(screen.getByRole('button', { name: 'Enregistrer' }));

    await waitFor(() => expect(adminApiMock.setSettings).toHaveBeenCalledWith({
      darija_script: 'arabic',
      tunisian_normalizer_enabled: false,
    }));
    expect(select).toHaveValue('arabic');
  });

  it('lets an admin opt into OpenAI typo correction', async () => {
    setRole('ADMIN');
    const user = userEvent.setup();
    render(<SettingsPage />);

    const checkbox = await screen.findByRole('checkbox', {
      name: 'Activer la correction du darija via OpenAI',
    });
    await user.click(checkbox);
    await user.click(screen.getByRole('button', { name: 'Enregistrer' }));

    await waitFor(() => expect(adminApiMock.setSettings).toHaveBeenCalledWith({
      darija_script: 'arabizi',
      tunisian_normalizer_enabled: true,
    }));
  });

  it('shows the setting read-only to supervisors', async () => {
    setRole('SUPERVISEUR');
    render(<SettingsPage />);

    const select = await screen.findByRole('combobox', {
      name: 'Écriture des réponses en darija',
    });

    expect(select).toBeDisabled();
    expect(screen.getByRole('checkbox', {
      name: 'Activer la correction du darija via OpenAI',
    })).toBeDisabled();
    expect(screen.queryByRole('button', { name: 'Enregistrer' })).not.toBeInTheDocument();
  });
});
