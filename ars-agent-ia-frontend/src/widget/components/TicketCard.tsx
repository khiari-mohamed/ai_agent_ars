import { useState } from 'react';
import { Check, Copy } from 'lucide-react';
import type { TicketCard as TicketCardData, TicketFieldKey } from '@/types/conversation';

interface TicketCardProps {
  card: TicketCardData;
  language: 'fr' | 'tn';
  onSendMessage?: (message: string) => boolean;
  onTicketAction?: (action: 'confirm' | 'correct') => boolean;
  disabled?: boolean;
  compact?: boolean;
}

const FIELD_LABELS: Record<TicketFieldKey, { fr: string; tn: string }> = {
  societe: { fr: 'Société', tn: 'الشركة' },
  adherent_nom: { fr: 'Nom de l’adhérent', tn: 'اسم المنخرط' },
  cin: { fr: 'CIN', tn: 'بطاقة التعريف' },
  matricule: { fr: 'Matricule', tn: 'المعرّف' },
  numero_bs: { fr: 'N° du bulletin de soins', tn: 'رقم بطاقة العلاج' },
  objet: { fr: 'Objet de la réclamation', tn: 'موضوع الشكاية' },
};

function renderValue(
  card: TicketCardData,
  field: TicketCardData['fields'][number],
  language: 'fr' | 'tn',
): string {
  if (!field.value) return language === 'fr' ? 'À fournir' : 'يلزم يتوفّر';
  if (card.status !== 'created' || field.key !== 'cin') return field.value;
  const lastFour = field.value.replace(/\D/g, '').slice(-4);
  return lastFour ? `•••• ${lastFour}` : '••••';
}

export default function TicketCard({
  card,
  language,
  onSendMessage,
  onTicketAction,
  disabled = false,
  compact = false,
}: TicketCardProps) {
  const [copyStatus, setCopyStatus] = useState<'idle' | 'copied' | 'error'>('idle');
  const total = card.progress.total;
  const progress = total ? Math.min(100, (card.progress.filled / total) * 100) : 0;
  const isFrench = language === 'fr';
  const title =
    card.status === 'created'
      ? isFrench
        ? 'Réclamation enregistrée'
        : 'تسجّلت الشكاية'
      : isFrench
        ? 'Récapitulatif de la réclamation'
        : 'ملخّص الشكاية';
  const statusLabel =
    card.status === 'collecting'
      ? isFrench
        ? 'Informations en cours'
        : 'قاعدين نجمعوا المعلومات'
      : isFrench
        ? 'À confirmer'
        : 'في انتظار التأكيد';

  const handleCopy = async () => {
    if (!card.reference || !navigator.clipboard?.writeText) {
      setCopyStatus('error');
      return;
    }
    try {
      await navigator.clipboard.writeText(card.reference);
      setCopyStatus('copied');
    } catch {
      setCopyStatus('error');
    }
  };

  return (
    <section
      className={`mx-auto my-3 w-full max-w-[90%] rounded-2xl border border-white/80 bg-white/80 shadow-glass-sm ${compact ? 'p-3' : 'p-4'}`}
      aria-label={title}
      dir="auto"
    >
      <div className="flex items-start justify-between gap-3">
        <div>
          <h3 className={`${compact ? 'text-xs' : 'text-sm'} font-semibold text-slate-800`}>{title}</h3>
          {card.status !== 'created' && (
            <span className="mt-1 inline-block rounded-full bg-slate-100 px-2 py-0.5 text-[10px] font-medium text-slate-600">
              {statusLabel}
            </span>
          )}
          <p className={`mt-1 ${compact ? 'text-[11px]' : 'text-xs'} text-slate-500`}>
            {isFrench
              ? `${card.progress.filled} sur ${total} informations recueillies`
              : `${card.progress.filled} من ${total} معلومات`}
          </p>
        </div>
        {card.status === 'created' && card.reference && (
          <div className="flex items-center gap-1.5 rounded-lg bg-sage-50 px-2 py-1 text-xs font-semibold text-sage-800">
            <span className="font-mono" dir="ltr">{card.reference}</span>
            <button
              type="button"
              onClick={() => void handleCopy()}
              className="rounded p-1 hover:bg-sage-100 focus-visible:outline focus-visible:outline-2 focus-visible:outline-sage-600"
              aria-label={isFrench ? 'Copier la référence' : 'انسخ الرقم المرجعي'}
              title={isFrench ? 'Copier la référence' : 'انسخ الرقم المرجعي'}
            >
              {copyStatus === 'copied' ? <Check className="h-3.5 w-3.5" aria-hidden /> : <Copy className="h-3.5 w-3.5" aria-hidden />}
            </button>
          </div>
        )}
      </div>

      <div
        className={`${compact ? 'mt-2' : 'mt-3'} h-1.5 overflow-hidden rounded-full bg-slate-200`}
        role="progressbar"
        aria-label={isFrench ? 'Progression des informations' : 'تقدّم المعلومات'}
        aria-valuemin={0}
        aria-valuemax={total}
        aria-valuenow={card.progress.filled}
      >
        <div className="h-full rounded-full bg-[#d62121] transition-all" style={{ width: `${progress}%` }} />
      </div>

      <dl className={`${compact ? 'mt-2' : 'mt-3'} divide-y divide-slate-200/70`}>
        {card.fields.map((field) => (
          <div
            key={field.key}
            className={`grid grid-cols-[minmax(0,1fr)_minmax(0,1.2fr)] gap-3 ${compact ? 'py-1 text-[11px]' : 'py-2 text-xs'}`}
          >
            <dt className="text-slate-500">{FIELD_LABELS[field.key][language]}</dt>
            <dd
              className={`break-words text-slate-800 ${field.key === 'matricule' || field.key === 'numero_bs' ? 'font-mono' : ''}`}
              dir={field.key === 'matricule' || field.key === 'numero_bs' ? 'ltr' : 'auto'}
            >
              {renderValue(card, field, language)}
            </dd>
          </div>
        ))}
      </dl>

      {card.status === 'confirming' && (onTicketAction || onSendMessage) && (
        <div className="mt-3 flex flex-wrap gap-2">
          <button
            type="button"
            onClick={() =>
              onTicketAction
                ? onTicketAction('confirm')
                : onSendMessage?.(isFrench ? 'Oui, c’est correct.' : 'Ey, s7i7.')
            }
            disabled={disabled}
            className="rounded-lg bg-[#d62121] px-3 py-2 text-xs font-medium text-white hover:bg-[#b51a1a] disabled:cursor-not-allowed disabled:opacity-50"
          >
            {isFrench ? 'Oui, c’est correct' : 'إي، صحيح'}
          </button>
          <button
            type="button"
            onClick={() =>
              onTicketAction
                ? onTicketAction('correct')
                : onSendMessage?.(isFrench ? 'Je souhaite corriger une information.' : 'Nheb nsalla7 ma3louma.')
            }
            disabled={disabled}
            className="rounded-lg border border-slate-300 px-3 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50"
          >
            {isFrench ? 'Corriger' : 'نصلّح'}
          </button>
        </div>
      )}

      {card.status === 'confirming' && !onSendMessage && (
        <p className="mt-3 text-xs text-slate-500">
          {isFrench ? 'Vous pouvez confirmer oralement.' : 'تنجم تأكّد بالصوت.'}
        </p>
      )}

      {copyStatus !== 'idle' && (
        <p className="mt-2 text-xs text-slate-600" role={copyStatus === 'error' ? 'alert' : 'status'}>
          {copyStatus === 'copied'
            ? isFrench
              ? 'Référence copiée.'
              : 'تمّ نسخ الرقم المرجعي.'
            : isFrench
              ? 'Impossible de copier la référence.'
              : 'تعذّر نسخ الرقم المرجعي.'}
        </p>
      )}
    </section>
  );
}
