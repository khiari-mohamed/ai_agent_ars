import { useEffect, useState } from 'react';
import { Check, Lock, Minus, ShieldCheck, SlidersHorizontal } from 'lucide-react';
import toast from 'react-hot-toast';
import { adminApi, type AdminSettings } from '@/lib/api-admin';
import { useAuthStore } from '@/store/authStore';
import PageHeader from '../components/PageHeader';
import type { UserRole } from '@/types/admin';

const LIMITS: ReadonlyArray<{ label: string; value: string; note: string }> = [
  { label: 'Durée de session admin', value: '30 minutes', note: 'Le jeton expire, reconnexion requise (pas de renouvellement).' },
  { label: 'Message texte (chat)', value: '1 000 caractères (défaut)', note: 'Valeur configurable côté serveur (maximum autorisé : 4 000).' },
  { label: 'Énoncé vocal', value: '3 Mo', note: 'Taille maximale d’un enregistrement.' },
  { label: 'Cadence vocale', value: '12 tours / minute', note: 'Au-delà, les tours sont refusés.' },
  { label: 'Inactivité vocale', value: '120 secondes', note: 'La session vocale est fermée.' },
];

const ROLES: ReadonlyArray<UserRole> = ['AGENT', 'SUPERVISEUR', 'ADMIN'];
const ROLE_LABELS: Record<UserRole, string> = { AGENT: 'Agent', SUPERVISEUR: 'Superviseur', ADMIN: 'Admin' };

const PERMISSIONS: ReadonlyArray<{ label: string; roles: ReadonlyArray<UserRole> }> = [
  { label: 'Tableau de bord, conversations, envoi d’email', roles: ['AGENT', 'SUPERVISEUR', 'ADMIN'] },
  { label: 'Tickets (consulter, changer statut et assignation)', roles: ['AGENT', 'SUPERVISEUR', 'ADMIN'] },
  { label: 'Base de savoirs : consulter et tester la recherche', roles: ['AGENT', 'SUPERVISEUR', 'ADMIN'] },
  { label: 'Base de savoirs : ajouter une entrée', roles: ['SUPERVISEUR', 'ADMIN'] },
  { label: 'Journaux d’audit', roles: ['SUPERVISEUR', 'ADMIN'] },
  { label: 'Choisir l’écriture du darija', roles: ['ADMIN'] },
  { label: 'Correction du darija via OpenAI', roles: ['ADMIN'] },
  { label: 'Base de savoirs : supprimer une entrée', roles: ['ADMIN'] },
  { label: 'Créer, désactiver ou réactiver un utilisateur', roles: ['ADMIN'] },
];

export default function SettingsPage() {
  const user = useAuthStore((state) => state.user);
  const isAdmin = user?.role === 'ADMIN';
  const [settings, setSettings] = useState<AdminSettings | null>(null);
  const [savedSettings, setSavedSettings] = useState<AdminSettings | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    let active = true;
    void adminApi.getSettings()
      .then((loadedSettings) => {
        if (!active) return;
        setSettings(loadedSettings);
        setSavedSettings(loadedSettings);
      })
      .catch((error: unknown) => {
        if (active) setLoadError(error instanceof Error ? error.message : 'Chargement impossible.');
      });
    return () => { active = false; };
  }, []);

  const saveSettings = async () => {
    if (!isAdmin || !settings || saving) return;
    setSaving(true);
    try {
      const updatedSettings = await adminApi.setSettings(settings);
      setSettings(updatedSettings);
      setSavedSettings(updatedSettings);
      toast.success('Paramètres des réponses enregistrés.');
    } catch (error) {
      toast.error(error instanceof Error ? error.message : 'Enregistrement impossible.');
    } finally {
      setSaving(false);
    }
  };
  const hasChanges = Boolean(settings && savedSettings && (
    settings.darija_script !== savedSettings.darija_script
    || settings.tunisian_normalizer_enabled !== savedSettings.tunisian_normalizer_enabled
  ));

  return (
    <div className="p-6 space-y-6 w-full">
      <PageHeader title="Paramètres" subtitle="Écriture et correction du darija, limites techniques et droits d’accès" />

      <p className="flex items-start gap-2 rounded-xl border border-surface-border bg-white/50 px-4 py-3 text-sm text-slate-600">
        <Lock className="mt-0.5 h-4 w-4 flex-shrink-0 text-slate-400" aria-hidden />
        Les limites techniques sont définies par le serveur. Les paramètres des réponses sont modifiables par un administrateur.
      </p>

      <section className="card p-5" aria-labelledby="darija-script-title">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <h2 id="darija-script-title" className="mb-1 text-sm font-semibold text-slate-700">
              Écriture des réponses en darija
            </h2>
            <p className="text-xs text-slate-500">
              Le choix s’applique dès la prochaine réponse. La voix conserve le texte arabe pour la synthèse vocale.
            </p>
          </div>
          <div className="flex items-center gap-3">
            <select
              aria-label="Écriture des réponses en darija"
              className="input-base min-w-48"
              value={settings?.darija_script ?? ''}
              disabled={!isAdmin || settings === null || saving}
              onChange={(event) => {
                const value = event.currentTarget.value;
                if ((value === 'arabizi' || value === 'arabic') && settings) {
                  setSettings({ ...settings, darija_script: value });
                }
              }}
            >
              <option value="" disabled>{loadError ? 'Indisponible' : 'Chargement…'}</option>
              <option value="arabizi">Arabizi (lettres latines)</option>
              <option value="arabic">Alphabet arabe</option>
            </select>
          </div>
        </div>
        <div className="mt-5 border-t border-surface-border pt-4">
          <label className="flex items-start gap-3 text-sm text-slate-700">
            <input
              type="checkbox"
              aria-label="Activer la correction du darija via OpenAI"
              className="mt-1"
              checked={settings?.tunisian_normalizer_enabled ?? false}
              disabled={!isAdmin || settings === null || saving}
              onChange={(event) => {
                if (settings) {
                  setSettings({ ...settings, tunisian_normalizer_enabled: event.currentTarget.checked });
                }
              }}
            />
            <span>
              <span className="font-medium">Corriger les fautes de darija avec OpenAI</span>
              <span className="mt-1 block text-xs text-slate-500">
                Désactivé par défaut. Les messages tunisiens en arabizi sont envoyés à OpenAI pour correction;
                les CIN, emails et noms détectés sont masqués. N’activez cette option qu’après validation
                de l’usage du fournisseur par l’ARS.
              </span>
            </span>
          </label>
        </div>
        {isAdmin && (
          <div className="mt-4 flex justify-end">
            <button
              type="button"
              className="btn-primary text-sm"
              disabled={!settings || !hasChanges || saving}
              onClick={() => void saveSettings()}
            >
              {saving ? 'Enregistrement…' : 'Enregistrer'}
            </button>
          </div>
        )}
        {loadError && <p role="alert" className="mt-3 text-sm text-red-600">{loadError}</p>}
        {!isAdmin && <p className="mt-3 text-xs text-slate-500">La modification est réservée aux administrateurs.</p>}
      </section>

      <section className="card p-5" aria-labelledby="limits-title">
        <h2 id="limits-title" className="mb-4 flex items-center gap-2 border-b border-surface-border pb-3 text-sm font-semibold text-slate-700">
          <SlidersHorizontal className="h-4 w-4 text-amber-500" aria-hidden />
          Limites techniques
        </h2>
        <dl className="divide-y divide-surface-border">
          {LIMITS.map((item) => (
            <div key={item.label} className="flex flex-wrap items-baseline justify-between gap-x-6 gap-y-1 py-3">
              <div>
                <dt className="text-sm font-medium text-slate-700">{item.label}</dt>
                <dd className="text-xs text-slate-500">{item.note}</dd>
              </div>
              <dd className="font-mono text-sm text-navy-600">{item.value}</dd>
            </div>
          ))}
        </dl>
      </section>

      <section className="card overflow-hidden" aria-labelledby="roles-title">
        <h2 id="roles-title" className="flex items-center gap-2 border-b border-surface-border px-5 py-4 text-sm font-semibold text-slate-700">
          <ShieldCheck className="h-4 w-4 text-sage-500" aria-hidden />
          Rôles et permissions
        </h2>
        <div className="overflow-x-auto">
          <table className="w-full text-sm" aria-label="Permissions par rôle">
            <thead>
              <tr className="border-b border-surface-border">
                <th scope="col" className="px-5 py-3 text-left text-xs font-semibold uppercase tracking-wide text-slate-500">Action</th>
                {ROLES.map((r) => (
                  <th key={r} scope="col" className="px-4 py-3 text-center text-xs font-semibold uppercase tracking-wide text-slate-500">{ROLE_LABELS[r]}</th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-surface-border">
              {PERMISSIONS.map((p) => (
                <tr key={p.label}>
                  <th scope="row" className="px-5 py-3 text-left font-normal text-slate-700">{p.label}</th>
                  {ROLES.map((r) => (
                    <td key={r} className="px-4 py-3 text-center">
                      {p.roles.includes(r)
                        ? <Check className="mx-auto h-4 w-4 text-sage-500" aria-label="Autorisé" />
                        : <Minus className="mx-auto h-4 w-4 text-slate-300" aria-label="Non autorisé" />}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}