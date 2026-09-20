'use client';
import type { ErrorInfo } from '@/models/types';
import { vi } from '@/content/vi';
import { useProcessingErrorViewModel } from './useProcessingErrorViewModel';

export default function ProcessingError({ message, info, onRetry, busy }: {
  message: string; info?: ErrorInfo | null; onRetry?: () => void; busy?: boolean;
}) {
  const { remaining, needsConfig } = useProcessingErrorViewModel(info);
  return <div className="error" role="alert"><div>{message}
    {needsConfig && <p>{vi.processingError.configHint}</p>}
    {remaining > 0 && <p>{vi.processingError.retryAfter(remaining)}</p>}
    <small>{vi.processingError.savedProgress}</small>
  </div>{onRetry && <button disabled={busy || remaining > 0} onClick={onRetry}>
    {remaining > 0 ? vi.processingError.wait(remaining) : needsConfig ? vi.processingError.retryConfigured : vi.home.retryProcessing}
  </button>}</div>;
}
