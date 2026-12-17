import { useQuery } from '@tanstack/react-query';
import { TrainerCard } from '../../components/TrainerCard';
import { fetchTrainers } from '../../lib/api';

export default function TrainersPage() {
  const trainersQuery = useQuery({
    queryKey: ['trainers'],
    queryFn: fetchTrainers,
  });

  const trainers = trainersQuery.data?.trainers ?? [];

  return (
    <div className="page-scroll">
      <h1 style={{ margin: '0 0 var(--space-4)', fontSize: 'var(--text-xl)' }}>
        Trainers &amp; Capacity
      </h1>
      {trainersQuery.isLoading ? (
        <div className="card">Loading trainers...</div>
      ) : trainers.length === 0 ? (
        <div className="card" style={{ color: 'var(--ink-secondary)', fontSize: 'var(--text-sm)' }}>
          No trainer records visible for your current scope.
        </div>
      ) : (
        <div
          style={{
            display: 'grid',
            gridTemplateColumns: 'repeat(auto-fill, minmax(min(100%, 340px), 1fr))',
            gap: 'var(--space-3)',
          }}
        >
          {trainers.map((t) => (
            <TrainerCard key={t.trainer_id} trainer={t} />
          ))}
        </div>
      )}
    </div>
  );
}
