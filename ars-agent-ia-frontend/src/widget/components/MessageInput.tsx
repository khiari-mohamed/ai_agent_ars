import { useEffect, useRef, useState, type ChangeEvent, type FormEvent, type KeyboardEvent } from 'react';
import { Paperclip, Send } from 'lucide-react';
import { cn } from '@/lib/utils';
import { MAX_TEXT_LENGTH } from '@/lib/ws/protocol';

interface MessageInputProps {
  /** Returns true when the message was actually sent; the field is cleared only then. */
  onSend: (content: string) => boolean;
  disabled?: boolean;
  /** Agent is answering: the user can keep typing but cannot send yet. */
  busy?: boolean;
  onUploadFiles?: (files: File[]) => void;
  onRemoveUpload?: (item: ChatUploadItem) => void;
  onRetryUpload?: (item: ChatUploadItem) => void;
  uploadItems?: ChatUploadItem[];
}

export interface ChatUploadItem {
  id: string;
  name: string;
  sizeBytes: number;
  status: 'uploading' | 'uploaded' | 'error';
  message?: string;
  attachmentId?: string;
  retryable?: boolean;
}

const MAX_HEIGHT_PX = 120;
const COUNTER_THRESHOLD = MAX_TEXT_LENGTH * 0.8;
const ACCEPTED_FILES = '.pdf,.jpg,.jpeg,.png,.webp';

export default function MessageInput({
  onSend,
  disabled = false,
  busy = false,
  onUploadFiles,
  onRemoveUpload,
  onRetryUpload,
  uploadItems = [],
}: MessageInputProps) {
  const [value, setValue] = useState('');
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const canSend = value.trim().length > 0 && !disabled && !busy;

  useEffect(() => {
    const el = textareaRef.current;
    if (!el) return;
    el.style.height = 'auto';
    el.style.height = `${Math.min(el.scrollHeight, MAX_HEIGHT_PX)}px`;
  }, [value]);

  useEffect(() => {
    if (!disabled) textareaRef.current?.focus();
  }, [disabled]);

  const submit = () => {
    if (!canSend) return;
    if (onSend(value.trim())) {
      setValue('');
      textareaRef.current?.focus();
    }
  };

  const handleSubmit = (event: FormEvent) => {
    event.preventDefault();
    submit();
  };

  const handleKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      submit();
    }
  };

  const handleFiles = (event: ChangeEvent<HTMLInputElement>) => {
    const files = Array.from(event.currentTarget.files ?? []);
    event.currentTarget.value = '';
    onUploadFiles?.(files);
  };

  return (
    <form onSubmit={handleSubmit} className="flex flex-col gap-2">
      <div className="flex items-end gap-2">
        <textarea
          ref={textareaRef}
          value={value}
          onChange={(e) => setValue(e.target.value)}
          onKeyDown={handleKeyDown}
          placeholder={busy ? "L'agent répond…" : 'Écrivez votre message…'}
          disabled={disabled}
          maxLength={MAX_TEXT_LENGTH}
          rows={1}
          aria-label="Message"
          className={cn(
            'flex-1 resize-none rounded-2xl border border-white/70 bg-white/55 backdrop-blur-md',
            'px-3.5 py-2.5 text-sm text-slate-800 placeholder:text-slate-400',
            'shadow-[inset_0_1px_2px_rgba(15,23,42,0.05)]',
            'focus:outline-none focus:ring-2 focus:ring-[#d62121]/25 focus:border-[#d62121]/40 focus:bg-white/75',
            'transition-all duration-150 scrollbar-hidden',
            'disabled:opacity-50 disabled:cursor-not-allowed',
            'max-h-[120px]',
          )}
        />
        <button
          type="submit"
          disabled={!canSend}
          aria-label="Envoyer"
          className={cn(
            'h-9 w-9 rounded-2xl flex items-center justify-center flex-shrink-0',
            'bg-gradient-to-br from-[#e5504f] via-[#d62121] to-[#a91717] text-white',
            'shadow-glow-red hover:shadow-glow-red-lg hover:-translate-y-0.5 active:translate-y-0 active:scale-95',
            'transition-all duration-150',
            'disabled:opacity-40 disabled:cursor-not-allowed disabled:pointer-events-none disabled:hover:translate-y-0 disabled:shadow-none',
            'focus-visible:ring-2 focus-visible:ring-red-300',
          )}
        >
          <Send className="h-4 w-4" aria-hidden />
        </button>
      </div>
      {onUploadFiles && (
        <div className="flex flex-col gap-1">
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
            <button
              type="button"
              onClick={() => fileInputRef.current?.click()}
              disabled={disabled || busy}
              className="inline-flex items-center gap-1.5 rounded-lg px-2 py-1 text-xs font-medium text-slate-600 hover:bg-white/60 disabled:cursor-not-allowed disabled:opacity-50"
            >
              <Paperclip className="h-3.5 w-3.5" aria-hidden />
              Joindre des documents
            </button>
            <span className="text-2xs text-slate-500">
              PDF, JPG, PNG ou WebP · 5 Mo maximum · 5 fichiers
            </span>
          </div>
          <p className="px-2 text-2xs text-slate-500">
            N’ajoutez que des documents que vous acceptez de partager avec l’ARS.
          </p>
          <input
            ref={fileInputRef}
            type="file"
            accept={ACCEPTED_FILES}
            multiple
            onChange={handleFiles}
            className="sr-only"
            aria-label="Choisir des documents à joindre"
          />
          {uploadItems.length > 0 && (
            <ul className="space-y-1 px-2" aria-live="polite">
              {uploadItems.map((item) => (
                <li
                  key={item.id}
                  className={cn(
                    'flex min-w-0 items-center gap-2 text-2xs',
                    item.status === 'error' ? 'text-red-600' : 'text-slate-600',
                  )}
                >
                  <span className="max-w-[45%] truncate" title={item.name} dir="auto">{item.name}</span>
                  <span>{formatFileSize(item.sizeBytes)}</span>
                  <span>{item.message ?? (item.status === 'uploading' ? 'Envoi…' : 'Joint')}</span>
                  {item.status === 'error' && item.retryable && onRetryUpload && (
                    <button
                      type="button"
                      onClick={() => onRetryUpload(item)}
                      disabled={disabled || busy}
                      className="underline underline-offset-2 disabled:opacity-50"
                    >
                      Réessayer
                    </button>
                  )}
                  {item.status !== 'uploading' && onRemoveUpload && (
                    <button
                      type="button"
                      onClick={() => onRemoveUpload(item)}
                      disabled={disabled || busy}
                      aria-label={`Retirer ${item.name}`}
                      className="underline underline-offset-2 disabled:opacity-50"
                    >
                      Retirer
                    </button>
                  )}
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
      {value.length >= COUNTER_THRESHOLD && (
        <span className="self-end pr-1 text-2xs text-slate-400" aria-live="polite">
          {value.length}/{MAX_TEXT_LENGTH}
        </span>
      )}
    </form>
  );
}

function formatFileSize(sizeBytes: number): string {
  if (sizeBytes < 1024) return `${sizeBytes} o`;
  return `${Math.ceil(sizeBytes / 1024)} Ko`;
}