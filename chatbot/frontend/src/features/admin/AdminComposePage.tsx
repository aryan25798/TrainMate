import { useMutation, useQuery } from '@tanstack/react-query';
import { Send } from 'lucide-react';
import { useState, type FormEvent } from 'react';
import { fetchAdminCoaches, sendAdminEmail } from '../../lib/api';

export default function AdminComposePage() {
  const coachesQuery = useQuery({
    queryKey: ['admin-coaches'],
    queryFn: fetchAdminCoaches,
  });

  const [coachId, setCoachId] = useState<string>('');
  const [subject, setSubject] = useState('');
  const [body, setBody] = useState('');
  const [feedback, setFeedback] = useState<{ kind: 'ok' | 'err'; text: string } | null>(null);

  const sendMutation = useMutation({
    mutationFn: sendAdminEmail,
    onSuccess: (data) => {
      setFeedback({ kind: 'ok', text: `Sent email #${data.email.email_id} to Coach inbox.` });
      setSubject('');
      setBody('');
    },
    onError: (err) => {
      setFeedback({
        kind: 'err',
        text: err instanceof Error ? err.message : 'Failed to send email',
      });
    },
  });

  const coaches = coachesQuery.data?.coaches ?? [];
  const selectedCoachId = coachId || (coaches[0] ? String(coaches[0].user_id) : '');

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    if (!selectedCoachId) return;
    setFeedback(null);
    sendMutation.mutate({
      recipient_coach_user_id: Number(selectedCoachId),
      subject,
      body,
    });
  };

  return (
    <div className="page-scroll">
      <div style={{ maxWidth: '640px' }}>
        <h1 style={{ margin: '0 0 var(--space-1)', fontSize: 'var(--text-xl)' }}>
          Send Simulated Admin Email
        </h1>
        <p
          style={{
            margin: '0 0 var(--space-4)',
            fontSize: 'var(--text-sm)',
            color: 'var(--ink-secondary)',
          }}
        >
          Dispatch a cohort intake request to a Coach inbox for sync testing.
        </p>

        <form
          className="card"
          onSubmit={handleSubmit}
          style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-4)' }}
        >
          <div>
            <label
              htmlFor="compose-coach"
              style={{
                display: 'block',
                fontSize: 'var(--text-sm)',
                fontWeight: 500,
                marginBottom: '6px',
              }}
            >
              Recipient Coach
            </label>
            <select
              id="compose-coach"
              className="input"
              value={selectedCoachId}
              onChange={(e) => setCoachId(e.target.value)}
              required
            >
              {coaches.map((c) => (
                <option key={c.user_id} value={c.user_id}>
                  {c.name} ({c.email})
                </option>
              ))}
            </select>
          </div>

          <div>
            <label
              htmlFor="compose-subject"
              style={{
                display: 'block',
                fontSize: 'var(--text-sm)',
                fontWeight: 500,
                marginBottom: '6px',
              }}
            >
              Subject
            </label>
            <input
              id="compose-subject"
              type="text"
              className="input"
              value={subject}
              onChange={(e) => setSubject(e.target.value)}
              placeholder="New Cohort Request: QEA26SD099"
              required
            />
          </div>

          <div>
            <label
              htmlFor="compose-body"
              style={{
                display: 'block',
                fontSize: 'var(--text-sm)',
                fontWeight: 500,
                marginBottom: '6px',
              }}
            >
              Email Body
            </label>
            <textarea
              id="compose-body"
              rows={7}
              className="textarea"
              value={body}
              onChange={(e) => setBody(e.target.value)}
              placeholder="Cohort code: QEA26SD099, Service line: QEA, Stream: Software Development, Required skill: Java, Spring Boot, Trainees: 40, Dates: 2026-09-10 to 2026-11-20, Location: Chennai"
              required
            />
          </div>

          {feedback ? (
            <div
              role="alert"
              style={{
                padding: 'var(--space-2) var(--space-3)',
                borderRadius: 'var(--radius-md)',
                background:
                  feedback.kind === 'ok' ? 'var(--status-success-bg)' : 'var(--status-danger-bg)',
                color:
                  feedback.kind === 'ok' ? 'var(--status-success-fg)' : 'var(--status-danger-fg)',
                fontSize: 'var(--text-sm)',
              }}
            >
              {feedback.text}
            </div>
          ) : null}

          <button
            type="submit"
            className="btn btn-primary"
            disabled={sendMutation.isPending || !selectedCoachId}
          >
            <Send size={16} strokeWidth={1.75} />
            <span>{sendMutation.isPending ? 'Sending...' : 'Send email'}</span>
          </button>
        </form>
      </div>
    </div>
  );
}
