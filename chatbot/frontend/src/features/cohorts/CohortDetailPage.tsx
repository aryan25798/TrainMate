import { useQuery, useQueryClient } from '@tanstack/react-query';
import { ArrowLeft, Edit3, RefreshCw, ShieldCheck, Trash2, UserCheck } from 'lucide-react';
import { useState, type FormEvent } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { HitlModal } from '../../components/HitlModal';
import { ScoreBreakdownCard } from '../../components/ScoreBreakdownCard';
import { StatusBadge } from '../../components/StatusBadge';
import {
  allocateCohort,
  deleteCohort,
  fetchCohortDetail,
  fetchTrainers,
  overrideCohortTrainer,
  reallocateCohort,
  updateCohort,
  updateCohortStatus,
} from '../../lib/api';
import { useAuth } from '../../lib/authContext';
import { hasPermission, type HITLRequest } from '../../lib/types';

const ALL_STATUSES = [
  'PENDING',
  'PROCESSING',
  'ASSIGNED',
  'UNASSIGNED',
  'ACTIVE',
  'COMPLETED',
  'CANCELLED',
];
const COACH_STATUSES = ['ACTIVE', 'COMPLETED', 'CANCELLED'];

export default function CohortDetailPage() {
  const { cohortId } = useParams();
  const idNum = Number(cohortId);
  const { user } = useAuth();
  const navigate = useNavigate();
  const queryClient = useQueryClient();

  const [pendingHitl, setPendingHitl] = useState<HITLRequest | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [actionInfo, setActionInfo] = useState<string | null>(null);

  const [editOpen, setEditOpen] = useState(false);
  const [editForm, setEditForm] = useState({
    required_skill: '',
    location: '',
    trainee_count: 1,
    start_date: '',
    end_date: '',
  });

  const [overrideOpen, setOverrideOpen] = useState(false);
  const [overrideTrainerId, setOverrideTrainerId] = useState<number>(0);
  const [overrideReason, setOverrideReason] = useState('');

  const [statusTarget, setStatusTarget] = useState('');
  const [statusReason, setStatusReason] = useState('');

  const detailQuery = useQuery({
    queryKey: ['cohort-detail', idNum],
    queryFn: () => fetchCohortDetail(idNum),
    enabled: Number.isFinite(idNum) && idNum > 0,
  });

  const trainersQuery = useQuery({
    queryKey: ['trainers-for-override'],
    queryFn: () => fetchTrainers(undefined, { limit: 50, offset: 0 }),
    enabled: hasPermission(user, 'allocation:override_trainer') && overrideOpen,
  });

  if (detailQuery.isLoading) {
    return (
      <div className="page-scroll">
        <div className="card">Loading cohort details...</div>
      </div>
    );
  }

  if (detailQuery.isError || !detailQuery.data?.cohort) {
    return (
      <div className="page-scroll">
        <div className="card">
          <p style={{ marginTop: 0 }}>Cohort not found or access denied.</p>
          <Link to="/cohorts" className="btn">
            Back to cohorts
          </Link>
        </div>
      </div>
    );
  }

  const { cohort, assigned_breakdown: breakdown } = detailQuery.data;
  const canUpdate = hasPermission(user, 'cohort:update');
  const canOverrideStatus = hasPermission(user, 'cohort:override_status');
  const canChangeStatus = hasPermission(user, 'cohort:change_status');
  const canOverrideTrainer = hasPermission(user, 'allocation:override_trainer');
  const canAllocate = hasPermission(user, 'allocation:run');
  const canDelete = hasPermission(user, 'cohort:delete');
  const statusOptions = canOverrideStatus ? ALL_STATUSES : COACH_STATUSES;

  const refreshDetail = async () => {
    await queryClient.invalidateQueries({ queryKey: ['cohort-detail', idNum] });
    await queryClient.invalidateQueries({ queryKey: ['cohorts'] });
  };

  const handleStatusSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (!statusTarget) return;
    setActionError(null);
    try {
      const res = await updateCohortStatus(cohort.cohort_id, {
        status: statusTarget,
        reason: statusReason || undefined,
        expected_version: cohort.version,
      });
      if (res.status === 'CONFIRMATION_REQUIRED' && res.hitl_request) {
        setPendingHitl(res.hitl_request);
        return;
      }
      setActionInfo(`Status updated to ${statusTarget}.`);
      await refreshDetail();
    } catch (err) {
      setActionError(err instanceof Error ? err.message : 'Status update failed');
    }
  };

  const handleAllocateOrReallocate = async () => {
    setActionError(null);
    try {
      if (cohort.assigned_trainer_id) {
        await reallocateCohort(cohort.cohort_id);
        setActionInfo('Cohort reallocated.');
      } else {
        await allocateCohort(cohort.cohort_id);
        setActionInfo('Allocation executed.');
      }
      await refreshDetail();
    } catch (err) {
      setActionError(err instanceof Error ? err.message : 'Allocation failed');
    }
  };

  const handleOverrideSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (!overrideTrainerId) return;
    setActionError(null);
    try {
      const res = await overrideCohortTrainer(cohort.cohort_id, {
        trainer_id: overrideTrainerId,
        reason: overrideReason,
      });
      setOverrideOpen(false);
      if (res.status === 'CONFIRMATION_REQUIRED' && res.hitl_request) {
        setPendingHitl(res.hitl_request);
        return;
      }
      await refreshDetail();
    } catch (err) {
      setActionError(err instanceof Error ? err.message : 'Override failed');
    }
  };

  const handleDelete = async () => {
    setActionError(null);
    try {
      const res = await deleteCohort(cohort.cohort_id, cohort.version);
      if (res.status === 'CONFIRMATION_REQUIRED' && res.hitl_request) {
        setPendingHitl(res.hitl_request);
        return;
      }
      navigate('/cohorts');
    } catch (err) {
      setActionError(err instanceof Error ? err.message : 'Delete failed');
    }
  };

  const selectedOverrideTrainer = trainersQuery.data?.trainers.find(
    (t) => t.trainer_id === overrideTrainerId,
  );

  return (
    <div className="page-scroll">
      <div
        style={{
          maxWidth: '860px',
          display: 'flex',
          flexDirection: 'column',
          gap: 'var(--space-4)',
        }}
      >
        <Link
          to="/cohorts"
          style={{
            display: 'inline-flex',
            alignItems: 'center',
            gap: '6px',
            fontSize: 'var(--text-sm)',
          }}
        >
          <ArrowLeft size={16} strokeWidth={1.75} />
          <span>All cohorts</span>
        </Link>

        {actionError ? (
          <div
            role="alert"
            className="card"
            style={{
              color: 'var(--status-danger-fg)',
              borderColor: 'var(--status-danger-border)',
              fontSize: 'var(--text-xs)',
            }}
          >
            {actionError}
          </div>
        ) : null}
        {actionInfo ? (
          <div
            className="card"
            style={{ color: 'var(--status-success-fg)', fontSize: 'var(--text-xs)' }}
          >
            {actionInfo}
          </div>
        ) : null}

        <section className="card">
          <div
            style={{
              display: 'flex',
              justifyContent: 'space-between',
              alignItems: 'center',
              flexWrap: 'wrap',
              gap: 'var(--space-2)',
            }}
          >
            <div>
              <h1 className="mono" style={{ margin: 0, fontSize: 'var(--text-xl)' }}>
                {cohort.cohort_code}
              </h1>
              <div style={{ fontSize: 'var(--text-sm)', color: 'var(--ink-secondary)' }}>
                {cohort.service_line} · {cohort.stream} · {cohort.vertical ?? 'General'}
              </div>
            </div>
            <StatusBadge status={cohort.status} />
          </div>

          <dl
            style={{
              display: 'grid',
              gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))',
              gap: 'var(--space-3)',
              marginTop: 'var(--space-4)',
              fontSize: 'var(--text-sm)',
            }}
          >
            <div>
              <dt style={{ color: 'var(--ink-secondary)', fontSize: 'var(--text-xs)' }}>
                Required Skill
              </dt>
              <dd style={{ margin: 0, fontWeight: 500 }}>{cohort.required_skill}</dd>
            </div>
            <div>
              <dt style={{ color: 'var(--ink-secondary)', fontSize: 'var(--text-xs)' }}>Dates</dt>
              <dd className="num" style={{ margin: 0 }}>
                {cohort.start_date} to {cohort.end_date}
              </dd>
            </div>
            <div>
              <dt style={{ color: 'var(--ink-secondary)', fontSize: 'var(--text-xs)' }}>
                Location &amp; Size
              </dt>
              <dd className="num" style={{ margin: 0 }}>
                {cohort.location} · {cohort.trainee_count} trainees
              </dd>
            </div>
            <div>
              <dt style={{ color: 'var(--ink-secondary)', fontSize: 'var(--text-xs)' }}>
                Assigned Trainer
              </dt>
              <dd style={{ margin: 0, fontWeight: 600 }}>
                {cohort.assigned_trainer_name ?? 'Unassigned'}
              </dd>
            </div>
          </dl>

          {canUpdate || canOverrideTrainer || canAllocate || canDelete ? (
            <div
              style={{
                display: 'flex',
                flexWrap: 'wrap',
                gap: 'var(--space-2)',
                marginTop: 'var(--space-4)',
                paddingTop: 'var(--space-3)',
                borderTop: '1px solid var(--border-subtle)',
              }}
            >
              {canUpdate ? (
                <button
                  type="button"
                  className="btn"
                  onClick={() => {
                    setEditForm({
                      required_skill: cohort.required_skill,
                      location: cohort.location,
                      trainee_count: cohort.trainee_count,
                      start_date: cohort.start_date,
                      end_date: cohort.end_date,
                    });
                    setEditOpen(true);
                  }}
                >
                  <Edit3 size={14} strokeWidth={1.75} aria-hidden="true" />
                  <span>Edit</span>
                </button>
              ) : null}
              {canAllocate ? (
                <button
                  type="button"
                  className="btn"
                  onClick={() => void handleAllocateOrReallocate()}
                >
                  <RefreshCw size={14} strokeWidth={1.75} aria-hidden="true" />
                  <span>{cohort.assigned_trainer_id ? 'Reallocate' : 'Allocate'}</span>
                </button>
              ) : null}
              {canOverrideTrainer ? (
                <button
                  type="button"
                  className="btn btn-primary"
                  onClick={() => {
                    setOverrideReason('');
                    setOverrideTrainerId(cohort.assigned_trainer_id ?? 0);
                    setOverrideOpen(true);
                  }}
                >
                  <UserCheck size={14} strokeWidth={1.75} aria-hidden="true" />
                  <span>Assign Trainer (Override)</span>
                </button>
              ) : null}
              {canDelete ? (
                <button
                  type="button"
                  className="btn btn-danger"
                  onClick={() => void handleDelete()}
                >
                  <Trash2 size={14} strokeWidth={1.75} aria-hidden="true" />
                  <span>Delete Cohort</span>
                </button>
              ) : null}
            </div>
          ) : null}

          {canOverrideStatus || canChangeStatus ? (
            <form
              onSubmit={(e) => void handleStatusSubmit(e)}
              style={{
                display: 'flex',
                flexWrap: 'wrap',
                gap: 'var(--space-2)',
                alignItems: 'center',
                marginTop: 'var(--space-3)',
              }}
            >
              <select
                className="input"
                aria-label="Select new cohort status"
                value={statusTarget || cohort.status}
                onChange={(e) => setStatusTarget(e.target.value)}
                style={{ width: '165px' }}
              >
                {statusOptions.map((st) => (
                  <option key={st} value={st}>
                    {st}
                  </option>
                ))}
              </select>
              {canOverrideStatus ? (
                <input
                  className="input"
                  aria-label="Status override reason"
                  placeholder="Reason for status change..."
                  value={statusReason}
                  onChange={(e) => setStatusReason(e.target.value)}
                  style={{ flex: '1 1 200px' }}
                />
              ) : null}
              <button type="submit" className="btn">
                <ShieldCheck size={14} strokeWidth={1.75} aria-hidden="true" />
                <span>Update Status</span>
              </button>
            </form>
          ) : null}
        </section>

        {breakdown ? (
          <ScoreBreakdownCard
            cohortCode={cohort.cohort_code}
            trainerName={cohort.assigned_trainer_name ?? undefined}
            breakdown={breakdown}
          />
        ) : null}
      </div>

      {editOpen ? (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="Edit cohort"
          style={{
            position: 'fixed',
            inset: 0,
            zIndex: 75,
            background: 'rgba(4, 9, 17, 0.65)',
            backdropFilter: 'blur(6px)',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            padding: 'var(--space-4)',
          }}
        >
          <form
            className="card"
            style={{
              width: '100%',
              maxWidth: '440px',
              display: 'flex',
              flexDirection: 'column',
              gap: 'var(--space-2)',
            }}
            onSubmit={(e) => {
              e.preventDefault();
              void updateCohort(cohort.cohort_id, {
                expected_version: cohort.version,
                ...editForm,
              })
                .then(async () => {
                  setEditOpen(false);
                  setActionInfo('Cohort updated.');
                  await refreshDetail();
                })
                .catch((err) =>
                  setActionError(err instanceof Error ? err.message : 'Update failed'),
                );
            }}
          >
            <h2 style={{ margin: 0, fontSize: 'var(--text-md)' }}>Edit {cohort.cohort_code}</h2>
            <label style={{ fontSize: 'var(--text-xs)' }}>
              Required Skills
              <input
                className="input"
                required
                value={editForm.required_skill}
                onChange={(e) => setEditForm({ ...editForm, required_skill: e.target.value })}
              />
            </label>
            <label style={{ fontSize: 'var(--text-xs)' }}>
              Location
              <input
                className="input"
                required
                value={editForm.location}
                onChange={(e) => setEditForm({ ...editForm, location: e.target.value })}
              />
            </label>
            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 'var(--space-2)' }}>
              <label style={{ fontSize: 'var(--text-xs)' }}>
                Start Date
                <input
                  type="date"
                  className="input"
                  required
                  value={editForm.start_date}
                  onChange={(e) => setEditForm({ ...editForm, start_date: e.target.value })}
                />
              </label>
              <label style={{ fontSize: 'var(--text-xs)' }}>
                End Date
                <input
                  type="date"
                  className="input"
                  required
                  value={editForm.end_date}
                  onChange={(e) => setEditForm({ ...editForm, end_date: e.target.value })}
                />
              </label>
            </div>
            <label style={{ fontSize: 'var(--text-xs)' }}>
              Trainee Count
              <input
                type="number"
                min={1}
                className="input"
                required
                value={editForm.trainee_count}
                onChange={(e) =>
                  setEditForm({ ...editForm, trainee_count: Number(e.target.value) })
                }
              />
            </label>
            <div
              style={{
                display: 'flex',
                gap: 'var(--space-2)',
                justifyContent: 'flex-end',
                marginTop: 'var(--space-2)',
              }}
            >
              <button type="button" className="btn" onClick={() => setEditOpen(false)}>
                Cancel
              </button>
              <button type="submit" className="btn btn-primary">
                Save Changes
              </button>
            </div>
          </form>
        </div>
      ) : null}

      {overrideOpen ? (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="Assign trainer override"
          style={{
            position: 'fixed',
            inset: 0,
            zIndex: 75,
            background: 'rgba(4, 9, 17, 0.65)',
            backdropFilter: 'blur(6px)',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            padding: 'var(--space-4)',
          }}
        >
          <form
            className="card"
            style={{
              width: '100%',
              maxWidth: '480px',
              display: 'flex',
              flexDirection: 'column',
              gap: 'var(--space-3)',
            }}
            onSubmit={(e) => void handleOverrideSubmit(e)}
          >
            <h2 style={{ margin: 0, fontSize: 'var(--text-md)' }}>
              Assign Trainer (Admin Override) — {cohort.cohort_code}
            </h2>
            <p style={{ margin: 0, fontSize: 'var(--text-xs)', color: 'var(--ink-secondary)' }}>
              Admin override can assign any trainer regardless of skill, window, or capacity.
              Warnings will be displayed on the confirmation card.
            </p>
            <label style={{ fontSize: 'var(--text-xs)' }}>
              Trainer
              <select
                className="input"
                required
                value={overrideTrainerId || ''}
                onChange={(e) => setOverrideTrainerId(Number(e.target.value))}
              >
                <option value="">Select a trainer...</option>
                {(trainersQuery.data?.trainers ?? []).map((t) => (
                  <option key={t.trainer_id} value={t.trainer_id}>
                    {t.name} ({t.skill_set} · {t.current_workload}/{t.max_workload})
                  </option>
                ))}
              </select>
            </label>
            {selectedOverrideTrainer ? (
              <div
                style={{
                  fontSize: 'var(--text-xs)',
                  padding: 'var(--space-2)',
                  borderRadius: 'var(--radius-md)',
                  background: 'var(--glass-secondary)',
                  border: '1px solid var(--glass-border)',
                }}
              >
                <div>
                  <strong>Skills:</strong> {selectedOverrideTrainer.skill_set}
                </div>
                <div>
                  <strong>Window:</strong> {selectedOverrideTrainer.available_from} to{' '}
                  {selectedOverrideTrainer.available_till}
                </div>
                <div>
                  <strong>Workload:</strong> {selectedOverrideTrainer.current_workload} /{' '}
                  {selectedOverrideTrainer.max_workload}
                </div>
              </div>
            ) : null}
            <label style={{ fontSize: 'var(--text-xs)' }}>
              Written Reason (required)
              <input
                className="input"
                required
                minLength={3}
                placeholder="Explain why this override is needed..."
                value={overrideReason}
                onChange={(e) => setOverrideReason(e.target.value)}
              />
            </label>
            <div style={{ display: 'flex', gap: 'var(--space-2)', justifyContent: 'flex-end' }}>
              <button type="button" className="btn" onClick={() => setOverrideOpen(false)}>
                Cancel
              </button>
              <button type="submit" className="btn btn-primary" disabled={!overrideTrainerId}>
                Preview Override
              </button>
            </div>
          </form>
        </div>
      ) : null}

      <HitlModal
        hitl={pendingHitl}
        onClose={() => setPendingHitl(null)}
        onResolved={(status) => {
          setPendingHitl(null);
          if (status === 'EXECUTED' && pendingHitl?.tool_name === 'delete_cohort') {
            navigate('/cohorts');
            return;
          }
          setActionInfo(`Confirmation recorded: ${status}`);
          void refreshDetail();
        }}
      />
    </div>
  );
}
