import { useQuery } from '@tanstack/react-query';
import { ArrowLeft } from 'lucide-react';
import { Link, useParams } from 'react-router-dom';
import { TrainerCard } from '../../components/TrainerCard';
import { fetchTrainerDetail } from '../../lib/api';

export default function TrainerDetailPage() {
  const { trainerId } = useParams();
  const idNum = Number(trainerId);

  const query = useQuery({
    queryKey: ['trainer-detail', idNum],
    queryFn: () => fetchTrainerDetail(idNum),
    enabled: Number.isFinite(idNum) && idNum > 0,
  });

  return (
    <div className="page-scroll">
      <div
        style={{
          maxWidth: '640px',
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
        {query.isLoading ? (
          <div className="card">Loading trainer...</div>
        ) : query.data?.trainer ? (
          <TrainerCard trainer={query.data.trainer} />
        ) : (
          <div className="card">Trainer not found or access denied.</div>
        )}
      </div>
    </div>
  );
}
