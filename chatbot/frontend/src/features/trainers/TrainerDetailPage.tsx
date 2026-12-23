import { useQuery, useQueryClient } from '@tanstack/react-query';
import { ArrowLeft, Edit3, Trash2 } from 'lucide-react';
import { useState, type FormEvent } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { HitlModal } from '../../components/HitlModal';
import { TrainerCard } from '../../components/TrainerCard';
import {
  deleteTrainer,
  fetchTrainerDetail,
  hardDeleteTrainerAdmin,
  restoreTrainerAdmin,
  updateTrainer,
} from '../../lib/api';
import { useAuth } from '../../lib/authContext';
import { hasPermission, type HITLRequest } from '../../lib/types';

export default function TrainerDetailPage() {
  const { trainerId } = useParams();
  const idNum = Number(trainerId);
  const { user } = useAuth();
  const navigate = useNavigate();
  const queryClient = useQueryClient();

  const [pendingHitl, setPendingHitl] = useState<HITLRequest | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [actionInfo, setActionInfo] = useState<string | null>(null);
  const [editOpen, setEditOpen] = useState(false);
  const [hardDeleteOpen, setHardDeleteOpen] = useState(false);
  const [confirmName, setConfirmName] = useState('');
  const [hardDeleteBusy, setHardDeleteBusy] = useState(false);
  const [editForm, setEditForm] = useState({
    skill_set: '',
    experience_years: 0,
    available_from: '',
    available_till: '',
    max_workload: 5,
  });

  const query = useQuery({
    queryKey: ['trainer-detail', idNum],
    queryFn: () => fetchTrainerDetail(idNum),
    enabled: Number.isFinite(idNum) && idNum > 0,
  });

  const trainer = query.data?.trainer;
  const canUpdate = hasPermission(user, 'trainer:bulk_update');
  const canDelete = hasPermission(user, 'trainer:delete');
  const canRestore = hasPermission(user, 'trainer:restore');
  const canHardDelete = hasPermission(user, 'trainer:hard_delete');
  const isSoftDeleted = Boolean((trainer as Record<string, unknown> | undefined)?.deleted_at);

  const handleEditSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (!trainer) return;
    setActionError(null);
    try {
      const res = await updateTrainer(trainer.trainer_id, editForm);
      setEditOpen(false);
      if (res.status === 'CONFIRMATION_REQUIRED' && res.hitl_request) {
        setPendingHitl(res.hitl_request);
        return;
      }
      setActionInfo('Trainer updated.');
      await queryClient.invalidateQueries({ queryKey: ['trainer-detail', idNum] });
      await queryClient.invalidateQueries({ queryKey: ['trainers'] });
    } catch (err) {
      setActionError(err instanceof Error ? err.message : 'Failed to update trainer');
    }
  };

  const handleDelete = async () => {
    if (!trainer) return;
    setActionError(null);
    try {
      const res = await deleteTrainer(trainer.trainer_id);
      if (res.status === 'CONFIRMATION_REQUIRED' && res.hitl_request) {
        setPendingHitl(res.hitl_request);
        return;
      }
      navigate('/trainers');
    } catch (err) {
      setActionError(err instanceof Error ? err.message : 'Failed to delete trainer');
    }
  };

  return (
    <div className="page-scroll">
      <div
        style={{
          maxWidth: '680px',
          display: 'flex',
          flexDirection: 'column',
          gap: 'var(--space-4)',
        }}
      >
        <Link
          to="/trainers"
          style={{
            display: 'inline-flex',
            alignItems: 'center',
            gap: '6px',
            fontSize: 'var(--text-sm)',
          }}
        >
          <ArrowLeft size={16} strokeWidth={1.75} />
          <span>All trainers</span>
        </Link>

        {actionError ? (
          <div
            role="alert"
            className="card"
            style={{ color: 'var(--status-danger-fg)', fontSize: 'var(--text-xs)' }}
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

        {query.isLoading ? (
          <div className="card">Loading trainer...</div>
        ) : trainer ? (
          <>
            <TrainerCard trainer={trainer} />
            {canUpdate || canDelete ? (
              <div style={{ display: 'flex', gap: 'var(--space-2)', flexWrap: 'wrap' }}>
                {canUpdate ? (
                  <button
                    type="button"
                    className="btn"
                    onClick={() => {
                      setEditForm({
                        skill_set: trainer.skill_set,
                        experience_years: trainer.experience_years,
                        available_from: trainer.available_from,
                        available_till: trainer.available_till,
                        max_workload: trainer.max_workload,
                      });
                      setEditOpen(true);
                    }}
                  >
                    <Edit3 size={14} strokeWidth={1.75} aria-hidden="true" />
                    <span>Edit Trainer</span>
                  </button>
                ) : null}
                {canDelete && !isSoftDeleted ? (
                  <button
                    type="button"
                    className="btn btn-danger"
                    onClick={() => void handleDelete()}
                  >
                    <Trash2 size={14} strokeWidth={1.75} aria-hidden="true" />
                    <span>Soft Delete Trainer</span>
                  </button>
                ) : null}
                {canRestore && isSoftDeleted ? (
                  <button
                    type="button"
                    className="btn btn-primary"
                    onClick={async () => {
                      setActionError(null);
                      try {
                        await restoreTrainerAdmin(trainer.trainer_id);
                        setActionInfo('Trainer restored.');
                        await queryClient.invalidateQueries({
                          queryKey: ['trainer-detail', idNum],
                        });
                        await queryClient.invalidateQueries({ queryKey: ['trainers'] });
                      } catch (err) {
                        setActionError(
                          err instanceof Error ? err.message : 'Failed to restore trainer',
                        );
                      }
                    }}
                  >
                    <span>Restore Trainer</span>
                  </button>
                ) : null}
                {canHardDelete && isSoftDeleted ? (
                  <button
                    type="button"
                    className="btn btn-danger"
                    onClick={() => {
                      setConfirmName('');
                      setHardDeleteOpen(true);
                    }}
                  >
                    <Trash2 size={14} strokeWidth={1.75} aria-hidden="true" />
                    <span>Permanent Delete</span>
                  </button>
                ) : null}
              </div>
            ) : null}
          </>
        ) : (
          <div className="card">Trainer not found or access denied.</div>
        )}
      </div>

      {editOpen && trainer ? (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="Edit trainer"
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
            onSubmit={(e) => void handleEditSubmit(e)}
          >
            <h2 style={{ margin: 0, fontSize: 'var(--text-md)' }}>Edit {trainer.name}</h2>
            <label style={{ fontSize: 'var(--text-xs)' }}>
              Skills
              <input
                className="input"
                required
                value={editForm.skill_set}
                onChange={(e) => setEditForm({ ...editForm, skill_set: e.target.value })}
              />
            </label>
            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 'var(--space-2)' }}>
              <label style={{ fontSize: 'var(--text-xs)' }}>
                Available From
                <input
                  type="date"
                  className="input"
                  required
                  value={editForm.available_from}
                  onChange={(e) => setEditForm({ ...editForm, available_from: e.target.value })}
                />
              </label>
              <label style={{ fontSize: 'var(--text-xs)' }}>
                Available Till
                <input
                  type="date"
                  className="input"
                  required
                  value={editForm.available_till}
                  onChange={(e) => setEditForm({ ...editForm, available_till: e.target.value })}
                />
              </label>
              <label style={{ fontSize: 'var(--text-xs)' }}>
                Experience (years)
                <input
                  type="number"
                  step="0.5"
                  min={0}
                  className="input"
                  value={editForm.experience_years}
                  onChange={(e) =>
                    setEditForm({ ...editForm, experience_years: Number(e.target.value) })
                  }
                />
              </label>
              <label style={{ fontSize: 'var(--text-xs)' }}>
                Max Workload
                <input
                  type="number"
                  min={1}
                  className="input"
                  value={editForm.max_workload}
                  onChange={(e) =>
                    setEditForm({ ...editForm, max_workload: Number(e.target.value) })
                  }
                />
              </label>
            </div>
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
                Preview Update
              </button>
            </div>
          </form>
        </div>
      ) : null}

      {hardDeleteOpen && trainer ? (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="Permanent delete trainer"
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
            onSubmit={async (e) => {
              e.preventDefault();
              setActionError(null);
              setHardDeleteBusy(true);
              try {
                await hardDeleteTrainerAdmin(trainer.trainer_id, confirmName);
                setHardDeleteOpen(false);
                await queryClient.invalidateQueries({ queryKey: ['trainers'] });
                navigate('/trainers');
              } catch (err) {
                setActionError(
                  err instanceof Error ? err.message : 'Permanent delete blocked by database',
                );
                setHardDeleteOpen(false);
              } finally {
                setHardDeleteBusy(false);
              }
            }}
          >
            <h2 style={{ margin: 0, fontSize: 'var(--text-md)', color: 'var(--status-danger-fg)' }}>
              Permanently Delete {trainer.name}
            </h2>
            <p style={{ margin: 0, fontSize: 'var(--text-xs)', color: 'var(--ink-secondary)' }}>
              This cannot be undone. Requires zero cohort history. Type{' '}
              <strong>{trainer.name}</strong> to confirm.
            </p>
            <input
              className="input"
              required
              aria-label="Confirm trainer name"
              placeholder={trainer.name}
              value={confirmName}
              onChange={(e) => setConfirmName(e.target.value)}
            />
            <div
              style={{
                display: 'flex',
                gap: 'var(--space-2)',
                justifyContent: 'flex-end',
                marginTop: 'var(--space-2)',
              }}
            >
              <button type="button" className="btn" onClick={() => setHardDeleteOpen(false)}>
                Cancel
              </button>
              <button
                type="submit"
                className="btn btn-danger"
                disabled={hardDeleteBusy || confirmName.trim() !== trainer.name.trim()}
              >
                {hardDeleteBusy ? 'Deleting...' : 'Permanently Delete'}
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
          if (status === 'EXECUTED' && pendingHitl?.tool_name === 'delete_trainer') {
            navigate('/trainers');
            return;
          }
          setActionInfo(`Confirmation recorded: ${status}`);
          void queryClient.invalidateQueries({ queryKey: ['trainer-detail', idNum] });
          void queryClient.invalidateQueries({ queryKey: ['trainers'] });
        }}
      />
    </div>
  );
}
