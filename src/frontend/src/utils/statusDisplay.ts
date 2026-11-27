export function isUnknownStatus(status: string | null | undefined): boolean {
  if (!status) return true;
  return status.trim().toLowerCase() === 'unknown';
}

export function formatStatusLabel(status: string | null | undefined): string {
  if (isUnknownStatus(status)) {
    return 'Status unknown';
  }
  return (status || '').replace(/_/g, ' ');
}

export function statusBadgeClass(status: string): string {
  switch (status.toLowerCase()) {
    case 'completed':
    case 'confirmed':
      return 'bg-emerald-950/70 text-emerald-300 border-emerald-700/60';
    case 'completion_unconfirmed':
      return 'bg-amber-950/70 text-amber-300 border-amber-700/60';
    case 'in_progress':
    case 'assigned':
    case 'proposed':
    case 'active':
      return 'bg-sky-950/70 text-sky-300 border-sky-700/60';
    case 'blocked':
      return 'bg-red-950/70 text-red-300 border-red-700/60';
    case 'unassigned':
      return 'bg-orange-950/70 text-orange-300 border-orange-700/60';
    case 'superseded':
    case 'reversed':
    case 'cancelled':
      return 'bg-slate-800 text-slate-400 border-slate-600 line-through';
    default:
      return 'bg-slate-800 text-slate-300 border-slate-700';
  }
}
