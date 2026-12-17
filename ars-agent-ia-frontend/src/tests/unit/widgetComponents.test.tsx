import { afterEach, describe, expect, it, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import MessageBubble from '@/widget/components/MessageBubble';
import MessageInput from '@/widget/components/MessageInput';
import SentimentPulse from '@/widget/components/SentimentPulse';
import TicketCard from '@/widget/components/TicketCard';
import type { Message } from '@/types/conversation';

const msg = (over: Partial<Message> = {}): Message => ({
  id: 'm1',
  conversationId: 'c1',
  role: 'assistant',
  content: 'Salam, kifech nنجم نعاونك',
  timestamp: '2026-11-10T10:00:00.000Z',
  tokensUsed: null,
  toolName: null,
  ...over,
});

const ticketCard = {
  status: 'confirming' as const,
  reference: null,
  progress: { filled: 2, total: 6 },
  fields: [
    { key: 'societe' as const, value: 'Demo ARS', filled: true },
    { key: 'adherent_nom' as const, value: 'Sana Test', filled: true },
    { key: 'cin' as const, value: '87654321', filled: true },
    { key: 'matricule' as const, value: null, filled: false },
    { key: 'numero_bs' as const, value: null, filled: false },
    { key: 'objet' as const, value: null, filled: false },
  ],
};

const clipboardDescriptor = Object.getOwnPropertyDescriptor(navigator, 'clipboard');
afterEach(() => {
  if (clipboardDescriptor) Object.defineProperty(navigator, 'clipboard', clipboardDescriptor);
  else Reflect.deleteProperty(navigator, 'clipboard');
});

describe('MessageBubble', () => {
  it('survives an invalid timestamp', () => {
    render(<MessageBubble message={msg({ timestamp: 'not-a-date', content: 'Bonjour' })} isLast={false} />);
    expect(screen.getByText('Bonjour')).toBeInTheDocument();
  });

  it('renders nothing for tool messages', () => {
    const { container } = render(<MessageBubble message={msg({ role: 'tool' })} isLast={false} />);
    expect(container).toBeEmptyDOMElement();
  });

  it('toggles to the Arabic-script text for Tunisian replies', async () => {
    const user = userEvent.setup();
    render(
      <MessageBubble
        message={msg({ language: 'tn', content: 'Marhba bik', ttsText: 'مرحبا بيك' })}
        isLast={false}
      />,
    );
    expect(screen.queryByText('مرحبا بيك')).not.toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'عرض بالعربية' }));
    expect(screen.getByText('مرحبا بيك')).toBeInTheDocument();
  });

  it('offers no toggle for French replies', () => {
    render(<MessageBubble message={msg({ language: 'fr', content: 'Bonjour', ttsText: 'Bonjour' })} isLast={false} />);
    expect(screen.queryByRole('button')).not.toBeInTheDocument();
  });
});

describe('MessageInput', () => {
  it('sends on Enter and clears when accepted', async () => {
    const user = userEvent.setup();
    const onSend = vi.fn(() => true);
    render(<MessageInput onSend={onSend} />);
    const box = screen.getByLabelText('Message');
    await user.type(box, 'Bonjour{Enter}');
    expect(onSend).toHaveBeenCalledWith('Bonjour');
    expect(box).toHaveValue('');
  });

  it('keeps the text when the send is refused', async () => {
    const user = userEvent.setup();
    render(<MessageInput onSend={() => false} />);
    const box = screen.getByLabelText('Message');
    await user.type(box, 'Bonjour{Enter}');
    expect(box).toHaveValue('Bonjour');
  });

  it('does not send on Shift+Enter', async () => {
    const user = userEvent.setup();
    const onSend = vi.fn(() => true);
    render(<MessageInput onSend={onSend} />);
    await user.type(screen.getByLabelText('Message'), 'a{Shift>}{Enter}{/Shift}b');
    expect(onSend).not.toHaveBeenCalled();
  });

  it('blocks sending while busy but still lets the user type', async () => {
    const user = userEvent.setup();
    const onSend = vi.fn(() => true);
    render(<MessageInput onSend={onSend} busy />);
    await user.type(screen.getByLabelText('Message'), 'abc{Enter}');
    expect(onSend).not.toHaveBeenCalled();
    expect(screen.getByLabelText('Message')).toHaveValue('abc');
    expect(screen.getByRole('button', { name: 'Envoyer' })).toBeDisabled();
  });

  it('is fully disabled when not connected', () => {
    render(<MessageInput onSend={() => true} disabled />);
    expect(screen.getByLabelText('Message')).toBeDisabled();
  });

  it('passes selected attachments to the upload handler', async () => {
    const user = userEvent.setup();
    const onUploadFiles = vi.fn();
    const file = new File(['%PDF-1.7'], 'claim.pdf', { type: 'application/pdf' });
    render(<MessageInput onSend={() => true} onUploadFiles={onUploadFiles} />);

    await user.upload(screen.getByLabelText('Choisir des documents à joindre'), file);

    expect(onUploadFiles).toHaveBeenCalledWith([file]);
  });

  it('shows attachment size and wires retry and remove actions', async () => {
    const user = userEvent.setup();
    const onRetryUpload = vi.fn();
    const onRemoveUpload = vi.fn();
    const item = {
      id: 'upload-1',
      name: 'claim.pdf',
      sizeBytes: 1500,
      status: 'error' as const,
      message: 'Temporary upload failure',
      retryable: true,
    };
    render(
      <MessageInput
        onSend={() => true}
        onUploadFiles={() => undefined}
        onRetryUpload={onRetryUpload}
        onRemoveUpload={onRemoveUpload}
        uploadItems={[item]}
      />,
    );

    expect(screen.getByText('2 Ko')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Réessayer' }));
    await user.click(screen.getByRole('button', { name: 'Retirer claim.pdf' }));

    expect(onRetryUpload).toHaveBeenCalledWith(item);
    expect(onRemoveUpload).toHaveBeenCalledWith(item);
  });

  it('does not offer retry for a non-retryable validation error', () => {
    render(
      <MessageInput
        onSend={() => true}
        onUploadFiles={() => undefined}
        onRetryUpload={() => undefined}
        uploadItems={[
          {
            id: 'upload-2',
            name: 'unsafe.exe',
            sizeBytes: 4,
            status: 'error',
            message: 'Format non pris en charge.',
            retryable: false,
          },
        ]}
      />,
    );

    expect(screen.queryByRole('button', { name: 'Réessayer' })).not.toBeInTheDocument();
  });
});

describe('SentimentPulse', () => {
  it('maps the score to the bar width and clamps out-of-range values', () => {
    const { rerender } = render(<SentimentPulse score={0} label="NEUTRE" />);
    expect(screen.getByTestId('sentiment-fill')).toHaveStyle({ width: '50%' });
    rerender(<SentimentPulse score={5} label="SATISFAIT" />);
    expect(screen.getByTestId('sentiment-fill')).toHaveStyle({ width: '100%' });
    rerender(<SentimentPulse score={-5} label="INSATISFAIT" />);
    expect(screen.getByTestId('sentiment-fill')).toHaveStyle({ width: '0%' });
  });

  describe('TicketCard', () => {
    it('shows progress, missing fields, and chat confirmation actions', async () => {
      const user = userEvent.setup();
      const onSendMessage = vi.fn(() => true);
      render(<TicketCard card={ticketCard} language="fr" onSendMessage={onSendMessage} />);

      expect(screen.getByText('À confirmer')).toBeInTheDocument();
      expect(screen.getByText('2 sur 6 informations recueillies')).toBeInTheDocument();
      expect(screen.getAllByText('À fournir')).toHaveLength(3);
      await user.click(screen.getByRole('button', { name: 'Oui, c’est correct' }));
      expect(onSendMessage).toHaveBeenCalledWith('Oui, c’est correct.');
    });

    it('keeps voice confirmation read-only and directs the caller to confirm aloud', () => {
      render(<TicketCard card={ticketCard} language="fr" />);

      expect(screen.getByText('Vous pouvez confirmer oralement.')).toBeInTheDocument();
      expect(screen.queryByRole('button')).not.toBeInTheDocument();
    });

    it('does not show quick replies while still collecting fields', () => {
      render(
        <TicketCard
          card={{ ...ticketCard, status: 'collecting' }}
          language="fr"
          onSendMessage={() => true}
        />,
      );

      expect(screen.getByText('Informations en cours')).toBeInTheDocument();
      expect(screen.queryByRole('button')).not.toBeInTheDocument();
    });

    it('uses the supplied Arabic waiting-for-confirmation label', () => {
      render(<TicketCard card={ticketCard} language="tn" />);

      expect(screen.getByText('في انتظار التأكيد')).toBeInTheDocument();
      expect(screen.queryByText('تستحقّ التأكيد')).not.toBeInTheDocument();
    });

    it('shows the created reference, masks CIN, and copies the plain reference', async () => {
      const user = userEvent.setup();
      const writeText = vi.fn().mockResolvedValue(undefined);
      Object.defineProperty(navigator, 'clipboard', {
        configurable: true,
        value: { writeText },
      });
      const card = {
        ...ticketCard,
        status: 'created' as const,
        reference: 'TKT-000004',
        progress: { filled: 6, total: 6 },
        fields: ticketCard.fields.map((field) =>
          field.key === 'cin'
            ? { ...field, value: '87654321', filled: true }
            : { ...field, value: field.value ?? 'test value', filled: true },
        ),
      };
      render(<TicketCard card={card} language="fr" />);

      expect(screen.getByText('TKT-000004')).toBeInTheDocument();
      expect(screen.getByText('•••• 4321')).toBeInTheDocument();
      expect(screen.queryByText('87654321')).not.toBeInTheDocument();
      await user.click(screen.getByRole('button', { name: 'Copier la référence' }));
      expect(writeText).toHaveBeenCalledWith('TKT-000004');
      expect(screen.getByText('Référence copiée.')).toBeInTheDocument();
    });
  });
});
