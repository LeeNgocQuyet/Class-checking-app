'use client';
import { useEffect, useState } from 'react';
import type { ErrorInfo } from '../../lib/types';

export default function ProcessingError({ message, info, onRetry, busy }: {
  message: string; info?: ErrorInfo | null; onRetry?: () => void; busy?: boolean;
}) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, []);
  const remaining = Math.max(0, Math.ceil((info?.retry_at || 0) - now / 1000));
  const needsConfig = info && ['AI_NOT_CONFIGURED', 'AI_AUTH_ERROR', 'AI_REQUEST_REJECTED',
    'AI_BUDGET_TOO_SMALL', 'AI_OUTPUT_TRUNCATED'].includes(info.code);
  return <div className="error" role="alert"><div>{message}
    {needsConfig && <p>Kiểm tra cấu hình AI và khởi động lại backend trước khi thử lại.</p>}
    {remaining > 0 && <p>Có thể thử lại sau khoảng {remaining} giây.</p>}
    <small>Các phần đã xử lý thành công được giữ lại.</small>
  </div>{onRetry && <button disabled={busy || remaining > 0} onClick={onRetry}>
    {remaining > 0 ? `Chờ ${remaining}s` : needsConfig ? 'Thử lại sau khi cập nhật cấu hình' : 'Thử xử lý lại'}
  </button>}</div>;
}
