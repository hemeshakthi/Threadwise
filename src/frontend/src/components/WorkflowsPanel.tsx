import React, { useEffect, useState } from 'react';
import { api } from '../api/client';
import { GeneratedReportItem, ReplyDraftItem, ResolvedCitation } from '../types';
import { EvidenceModal } from './EvidenceModal';
import {
  AlertTriangle,
  Calendar,
  CheckCircle2,
  ClipboardCopy,
  Download,
  FileCheck,
  Info,
  MessageSquarePlus,
  RefreshCw,
  Save,
  UserPlus,
} from 'lucide-react';

interface WorkflowsPanelProps {
  workspaceId: string;
  initialReplyTarget?: { targetType: 'message' | 'thread' | 'answer' | 'custom'; targetId?: string; targetText?: string } | null;
}

type WorkflowSubTab = 'reply' | 'agenda' | 'onboarding';

export const WorkflowsPanel: React.FC<WorkflowsPanelProps> = ({ workspaceId, initialReplyTarget }) => {
  const [subTab, setSubTab] = useState<WorkflowSubTab>('reply');
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [activeCitation, setActiveCitation] = useState<ResolvedCitation | null>(null);

  // Smart Reply state
  const [targetType, setTargetType] = useState<'message' | 'thread' | 'answer' | 'custom'>(
    initialReplyTarget?.targetType || 'custom'
  );
  const [targetId, setTargetId] = useState<string>(initialReplyTarget?.targetId || '');
  const [targetText, setTargetText] = useState<string>(initialReplyTarget?.targetText || '');
  const [replyIntent, setReplyIntent] = useState('clarify');
  const [replyTone, setReplyTone] = useState('concise_professional');
  const [replyLength, setReplyLength] = useState<'short' | 'medium' | 'detailed'>('medium');
  const [activeDraft, setActiveDraft] = useState<ReplyDraftItem | null>(null);
  const [draftEdit, setDraftEdit] = useState('');
  const [draftsHistory, setDraftsHistory] = useState<ReplyDraftItem[]>([]);
  const [generatingReply, setGeneratingReply] = useState(false);

  // Meeting Agenda state
  const [meetingDt, setMeetingDt] = useState('');
  const [confirmedAttendees, setConfirmedAttendees] = useState('');
  const [agendaTopics, setAgendaTopics] = useState('');
  const [agendaStart, setAgendaStart] = useState('');
  const [agendaEnd, setAgendaEnd] = useState('');
  const [activeAgenda, setActiveAgenda] = useState<GeneratedReportItem | null>(null);
  const [agendaEdit, setAgendaEdit] = useState('');
  const [generatingAgenda, setGeneratingAgenda] = useState(false);

  // Onboarding Brief state
  const [onboardRole, setOnboardRole] = useState('Backend / Payments Engineer');
  const [onboardCutoff, setOnboardCutoff] = useState('');
  const [activeOnboarding, setActiveOnboarding] = useState<GeneratedReportItem | null>(null);
  const [onboardingEdit, setOnboardingEdit] = useState('');
  const [generatingOnboard, setGeneratingOnboard] = useState(false);

  useEffect(() => {
    if (initialReplyTarget) {
      setSubTab('reply');
      setTargetType(initialReplyTarget.targetType);
      setTargetId(initialReplyTarget.targetId || '');
      setTargetText(initialReplyTarget.targetText || '');
    }
  }, [initialReplyTarget]);

  const loadPersisted = async () => {
    try {
      const [drafts, agendas, onboardings] = await Promise.all([
        api.listReplyDrafts(workspaceId),
        api.listReports(workspaceId, 'meeting_agenda'),
        api.listReports(workspaceId, 'onboarding_brief'),
      ]);
      setDraftsHistory(drafts);
      if (drafts.length > 0 && !activeDraft) {
        setActiveDraft(drafts[0]);
        setDraftEdit(drafts[0].edited_text);
      }
      if (agendas.length > 0 && !activeAgenda) {
        setActiveAgenda(agendas[0]);
        setAgendaEdit(agendas[0].edited_markdown);
      }
      if (onboardings.length > 0 && !activeOnboarding) {
        setActiveOnboarding(onboardings[0]);
        setOnboardingEdit(onboardings[0].edited_markdown);
      }
    } catch {
      // ignore initial load error on empty workspace
    }
  };

  useEffect(() => {
    loadPersisted();
  }, [workspaceId]);

  const handleGenerateReply = async () => {
    setGeneratingReply(true);
    setError(null);
    setNotice(null);
    try {
      const res = await api.createReplyDraft(workspaceId, {
        target_type: targetId ? targetType : 'custom',
        target_id: targetId || undefined,
        target_text: targetText || 'status update',
        intent: replyIntent,
        tone: replyTone,
        length_pref: replyLength,
      });
      setActiveDraft(res);
      setDraftEdit(res.edited_text);
      await loadPersisted();
    } catch (err: any) {
      setError(err.message || 'Reply generation failed');
    } finally {
      setGeneratingReply(false);
    }
  };

  const handleSaveDraft = async () => {
    if (!activeDraft) return;
    setError(null);
    try {
      const upd = await api.updateReplyDraft(workspaceId, activeDraft.id, draftEdit);
      setActiveDraft(upd);
      setDraftEdit(upd.edited_text);
      setNotice(`Saved draft version v${upd.version}. Still NOT sent.`);
    } catch (err: any) {
      setError(err.message || 'Failed to save draft');
    }
  };

  const handleTransform = async (action: 'shorten' | 'clearer' | 'change_tone' | 'regenerate') => {
    if (!activeDraft) return;
    setError(null);
    try {
      const res = await api.transformReplyDraft(workspaceId, activeDraft.id, action);
      setActiveDraft(res);
      setDraftEdit(res.edited_text);
      setNotice(`Created v${res.version} (${action}).`);
      await loadPersisted();
    } catch (err: any) {
      setError(err.message || 'Transform failed');
    }
  };

  const handleCopyDraft = async () => {
    if (!activeDraft) return;
    try {
      if (navigator.clipboard) {
        await navigator.clipboard.writeText(draftEdit);
      }
      const res = await api.markReplyDraftCopied(workspaceId, activeDraft.id);
      setActiveDraft(res);
      setNotice('Copied to clipboard. Draft is NOT sent automatically.');
    } catch (err: any) {
      setError(err.message || 'Copy failed');
    }
  };

  const handleGenerateAgenda = async () => {
    setGeneratingAgenda(true);
    setError(null);
    try {
      const res = await api.createMeetingAgenda(workspaceId, {
        meeting_datetime: meetingDt || undefined,
        topics: agendaTopics.split(',').map((s) => s.trim()).filter(Boolean),
        participants: confirmedAttendees.split(',').map((s) => s.trim()).filter(Boolean),
        start_date: agendaStart || undefined,
        end_date: agendaEnd || undefined,
        parent_report_id: activeAgenda?.id,
      });
      setActiveAgenda(res);
      setAgendaEdit(res.edited_markdown);
    } catch (err: any) {
      setError(err.message || 'Failed to generate meeting agenda');
    } finally {
      setGeneratingAgenda(false);
    }
  };

  const handleGenerateOnboarding = async () => {
    setGeneratingOnboard(true);
    setError(null);
    try {
      const res = await api.createOnboardingBrief(workspaceId, {
        role: onboardRole,
        cutoff_date: onboardCutoff || undefined,
        parent_report_id: activeOnboarding?.id,
      });
      setActiveOnboarding(res);
      setOnboardingEdit(res.edited_markdown);
    } catch (err: any) {
      setError(err.message || 'Failed to generate onboarding brief');
    } finally {
      setGeneratingOnboard(false);
    }
  };

  const handleSaveReport = async (rep: GeneratedReportItem, editedMd: string, isAgenda: boolean) => {
    setError(null);
    try {
      const upd = await api.updateReport(workspaceId, rep.id, editedMd);
      if (isAgenda) {
        setActiveAgenda(upd);
        setAgendaEdit(upd.edited_markdown);
      } else {
        setActiveOnboarding(upd);
        setOnboardingEdit(upd.edited_markdown);
      }
      setNotice(`Saved v${upd.version}.`);
    } catch (err: any) {
      setError(err.message || 'Failed to save edits');
    }
  };

  return (
    <div data-testid="workflows-panel" className="space-y-5">
      {/* Sub-tabs */}
      <div className="bg-slate-900/80 border border-slate-800 rounded-2xl p-4 flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap gap-2">
          <button
            onClick={() => setSubTab('reply')}
            className={`flex items-center space-x-1.5 px-3.5 py-2 rounded-xl text-xs font-semibold transition ${
              subTab === 'reply' ? 'bg-emerald-600 text-white' : 'bg-slate-950 border border-slate-800 text-slate-300'
            }`}
          >
            <MessageSquarePlus className="w-4 h-4" />
            <span>Smart Reply Studio</span>
          </button>
          <button
            onClick={() => setSubTab('agenda')}
            className={`flex items-center space-x-1.5 px-3.5 py-2 rounded-xl text-xs font-semibold transition ${
              subTab === 'agenda' ? 'bg-emerald-600 text-white' : 'bg-slate-950 border border-slate-800 text-slate-300'
            }`}
          >
            <Calendar className="w-4 h-4" />
            <span>Meeting Prep Agenda</span>
          </button>
          <button
            onClick={() => setSubTab('onboarding')}
            className={`flex items-center space-x-1.5 px-3.5 py-2 rounded-xl text-xs font-semibold transition ${
              subTab === 'onboarding' ? 'bg-emerald-600 text-white' : 'bg-slate-950 border border-slate-800 text-slate-300'
            }`}
          >
            <UserPlus className="w-4 h-4" />
            <span>New Member Onboarding</span>
          </button>
        </div>
        <span className="text-[11px] text-slate-400">All drafts remain local &amp; never auto-send.</span>
      </div>

      {error && <div className="p-3 rounded-xl bg-red-950/50 border border-red-800 text-xs text-red-200">{error}</div>}
      {notice && <div className="p-3 rounded-xl bg-emerald-950/40 border border-emerald-700/60 text-xs text-emerald-200">{notice}</div>}

      {/* A. SMART REPLY STUDIO */}
      {subTab === 'reply' && (
        <div data-testid="smart-reply-studio" className="grid grid-cols-1 lg:grid-cols-2 gap-5">
          <div className="bg-slate-900/80 border border-slate-800 rounded-2xl p-5 space-y-3">
            <h3 className="text-sm font-bold text-white">1. Target Context &amp; Controls</h3>
            <textarea
              rows={3}
              value={targetText}
              onChange={(e) => setTargetText(e.target.value)}
              placeholder="Paste a message/topic (e.g. 'payments webhook status' or 'deployment blocker')..."
              className="w-full bg-slate-950 border border-slate-700 rounded-xl px-3 py-2 text-xs text-white"
            />
            <div className="grid grid-cols-3 gap-2 text-xs">
              <select value={replyIntent} onChange={(e) => setReplyIntent(e.target.value)} className="bg-slate-950 border border-slate-700 rounded-lg px-2 py-1.5 text-slate-200">
                <option value="clarify">Clarify</option>
                <option value="status_update">Status update</option>
                <option value="blocker_followup">Blocker follow-up</option>
                <option value="decision_followup">Decision follow-up</option>
              </select>
              <select value={replyTone} onChange={(e) => setReplyTone(e.target.value)} className="bg-slate-950 border border-slate-700 rounded-lg px-2 py-1.5 text-slate-200">
                <option value="concise_professional">Concise professional</option>
                <option value="friendly_team">Friendly team</option>
                <option value="direct_factual">Direct factual</option>
              </select>
              <select value={replyLength} onChange={(e) => setReplyLength(e.target.value as any)} className="bg-slate-950 border border-slate-700 rounded-lg px-2 py-1.5 text-slate-200">
                <option value="short">Short</option>
                <option value="medium">Medium</option>
                <option value="detailed">Detailed</option>
              </select>
            </div>
            <button
              onClick={handleGenerateReply}
              disabled={generatingReply}
              className="w-full py-2 rounded-xl bg-emerald-600 hover:bg-emerald-500 text-white text-xs font-semibold disabled:opacity-50"
            >
              {generatingReply ? 'Drafting Grounded Reply...' : 'Generate Grounded Reply Draft'}
            </button>

            {draftsHistory.length > 0 && (
              <div className="pt-2 border-t border-slate-800 space-y-1.5">
                <div className="text-[11px] font-semibold text-slate-400">Saved Drafts ({draftsHistory.length})</div>
                {draftsHistory.slice(0, 4).map((d) => (
                  <button
                    key={d.id}
                    onClick={() => { setActiveDraft(d); setDraftEdit(d.edited_text); }}
                    className="w-full text-left p-2 rounded-lg bg-slate-950 border border-slate-800 hover:border-emerald-600 text-xs text-slate-300 truncate"
                  >
                    v{d.version} ({d.tone}): {d.target_excerpt.slice(0, 50)}
                  </button>
                ))}
              </div>
            )}
          </div>

          <div className="bg-slate-900/80 border border-slate-800 rounded-2xl p-5 space-y-3">
            <div className="flex items-center justify-between">
              <h3 className="text-sm font-bold text-white">2. Editable Draft &amp; Pre-Copy Claim Review</h3>
              {activeDraft && (
                <span className="text-[10px] px-2 py-0.5 rounded bg-slate-800 text-emerald-300 font-mono">
                  v{activeDraft.version} • sent={String(activeDraft.is_sent)}
                </span>
              )}
            </div>

            {activeDraft?.provider_notice && (
              <div className="p-2.5 rounded-lg bg-slate-950 border border-slate-800 text-[11px] text-slate-400 flex items-center space-x-2">
                <Info className="w-3.5 h-3.5 text-sky-400 shrink-0" />
                <span>{activeDraft.provider_notice}</span>
              </div>
            )}

            {activeDraft && activeDraft.contradictions.length > 0 && (
              <div className="p-2.5 rounded-lg bg-red-950/30 border border-red-800/60 text-xs text-red-200 space-y-1">
                <div className="font-semibold flex items-center space-x-1"><AlertTriangle className="w-3.5 h-3.5" /><span>Contradictions Detected</span></div>
                {activeDraft.contradictions.map((c, i) => <div key={i}>• {c}</div>)}
              </div>
            )}

            <textarea
              rows={5}
              value={draftEdit}
              onChange={(e) => setDraftEdit(e.target.value)}
              placeholder="Generated draft appears here..."
              className="w-full bg-slate-950 border border-slate-700 rounded-xl px-3 py-2 text-xs text-white"
            />

            {activeDraft && (
              <>
                <div className="flex flex-wrap gap-2 text-xs">
                  <button onClick={() => handleTransform('shorten')} className="px-2.5 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-200">Shorten</button>
                  <button onClick={() => handleTransform('clearer')} className="px-2.5 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-200">Make Clearer</button>
                  <button onClick={() => handleTransform('change_tone')} className="px-2.5 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-200">Switch Tone</button>
                  <button onClick={() => handleTransform('regenerate')} className="px-2.5 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-200 flex items-center space-x-1"><RefreshCw className="w-3 h-3" /><span>Regenerate</span></button>
                  <button onClick={handleSaveDraft} className="px-2.5 py-1 rounded-lg bg-sky-950/70 border border-sky-700/60 text-sky-200 flex items-center space-x-1"><Save className="w-3 h-3" /><span>Save Edit</span></button>
                  <button onClick={handleCopyDraft} className="px-2.5 py-1 rounded-lg bg-emerald-700 hover:bg-emerald-600 text-white flex items-center space-x-1"><ClipboardCopy className="w-3 h-3" /><span>Copy Draft</span></button>
                </div>

                {/* Pre-copy Claim / Evidence Review */}
                <div className="pt-2 border-t border-slate-800 space-y-1.5">
                  <div className="text-[11px] font-semibold uppercase text-slate-400 flex items-center space-x-1">
                    <FileCheck className="w-3.5 h-3.5 text-emerald-400" />
                    <span>Pre-Copy Claims &amp; Uncertainty Review</span>
                  </div>
                  {activeDraft.claims_review.map((cl, i) => (
                    <div key={i} className="text-[11px] bg-slate-950 border border-slate-800 rounded-lg px-2.5 py-1.5 flex items-center justify-between gap-2">
                      <span className="text-slate-300">[{cl.epistemic_status}] {cl.claim_text}</span>
                      {cl.evidence_ids[0] && (
                        <button
                          onClick={async () => setActiveCitation(await api.resolveEvidence(workspaceId, cl.evidence_ids[0]))}
                          className="text-emerald-400 underline shrink-0"
                        >
                          Source
                        </button>
                      )}
                    </div>
                  ))}
                  {activeDraft.uncertain_points.map((u, i) => (
                    <div key={`u-${i}`} className="text-[11px] text-amber-300">• Uncertain: {u}</div>
                  ))}
                </div>
              </>
            )}
          </div>
        </div>
      )}

      {/* B. MEETING PREP ASSISTANT */}
      {subTab === 'agenda' && (
        <div data-testid="meeting-agenda-panel" className="bg-slate-900/80 border border-slate-800 rounded-2xl p-5 space-y-4">
          <div className="grid grid-cols-1 md:grid-cols-6 gap-2.5 text-xs">
            <input value={meetingDt} onChange={(e) => setMeetingDt(e.target.value)} placeholder="Meeting date/time (optional)" className="bg-slate-950 border border-slate-700 rounded-lg px-2.5 py-1.5 text-white" />
            <input value={confirmedAttendees} onChange={(e) => setConfirmedAttendees(e.target.value)} placeholder="Confirmed attendees (comma-sep)" className="bg-slate-950 border border-slate-700 rounded-lg px-2.5 py-1.5 text-white" />
            <input value={agendaTopics} onChange={(e) => setAgendaTopics(e.target.value)} placeholder="Topics filter (comma-sep)" className="bg-slate-950 border border-slate-700 rounded-lg px-2.5 py-1.5 text-white" />
            <input type="date" value={agendaStart} onChange={(e) => setAgendaStart(e.target.value)} title="Source start date" className="bg-slate-950 border border-slate-700 rounded-lg px-2.5 py-1.5 text-slate-200" />
            <input type="date" value={agendaEnd} onChange={(e) => setAgendaEnd(e.target.value)} title="Source end date" className="bg-slate-950 border border-slate-700 rounded-lg px-2.5 py-1.5 text-slate-200" />
            <button onClick={handleGenerateAgenda} disabled={generatingAgenda} className="py-1.5 px-3 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white font-semibold disabled:opacity-50">
              {generatingAgenda ? 'Generating...' : 'Generate Agenda'}
            </button>
          </div>
          {activeAgenda && (
            <div className="space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                <span className="font-bold text-white">{activeAgenda.title} (v{activeAgenda.version})</span>
                <div className="flex gap-2">
                  <button onClick={() => handleSaveReport(activeAgenda, agendaEdit, true)} className="px-2.5 py-1 rounded-lg bg-sky-950/70 border border-sky-700/60 text-sky-200 flex items-center space-x-1"><Save className="w-3 h-3" /><span>Save Version</span></button>
                  <a href={api.getReportExportUrl(workspaceId, activeAgenda.id)} className="px-2.5 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 text-emerald-300 flex items-center space-x-1"><Download className="w-3 h-3" /><span>Export .md</span></a>
                </div>
              </div>
              <textarea rows={12} value={agendaEdit} onChange={(e) => setAgendaEdit(e.target.value)} className="w-full bg-slate-950 border border-slate-700 rounded-xl p-3 font-mono text-xs text-slate-200" />
            </div>
          )}
        </div>
      )}

      {/* C. NEW MEMBER ONBOARDING BRIEF */}
      {subTab === 'onboarding' && (
        <div data-testid="onboarding-panel" className="bg-slate-900/80 border border-slate-800 rounded-2xl p-5 space-y-4">
          <div className="grid grid-cols-1 md:grid-cols-3 gap-3 text-xs">
            <input value={onboardRole} onChange={(e) => setOnboardRole(e.target.value)} placeholder="Target role / team area" className="bg-slate-950 border border-slate-700 rounded-lg px-2.5 py-1.5 text-white" />
            <input type="date" value={onboardCutoff} onChange={(e) => setOnboardCutoff(e.target.value)} placeholder="Historical cutoff date (optional)" className="bg-slate-950 border border-slate-700 rounded-lg px-2.5 py-1.5 text-slate-200" />
            <button onClick={handleGenerateOnboarding} disabled={generatingOnboard} className="py-1.5 px-3 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white font-semibold disabled:opacity-50">
              {generatingOnboard ? 'Building Brief...' : 'Generate Onboarding Brief'}
            </button>
          </div>
          {activeOnboarding && (
            <div className="space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                <span className="font-bold text-white flex items-center space-x-1.5"><CheckCircle2 className="w-4 h-4 text-emerald-400" /><span>{activeOnboarding.title} (v{activeOnboarding.version})</span></span>
                <div className="flex gap-2">
                  <button onClick={() => handleSaveReport(activeOnboarding, onboardingEdit, false)} className="px-2.5 py-1 rounded-lg bg-sky-950/70 border border-sky-700/60 text-sky-200 flex items-center space-x-1"><Save className="w-3 h-3" /><span>Save Version</span></button>
                  <a href={api.getReportExportUrl(workspaceId, activeOnboarding.id)} className="px-2.5 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 text-emerald-300 flex items-center space-x-1"><Download className="w-3 h-3" /><span>Export .md</span></a>
                </div>
              </div>
              <textarea rows={12} value={onboardingEdit} onChange={(e) => setOnboardingEdit(e.target.value)} className="w-full bg-slate-950 border border-slate-700 rounded-xl p-3 font-mono text-xs text-slate-200" />
            </div>
          )}
        </div>
      )}

      {activeCitation && <EvidenceModal workspaceId={workspaceId} citation={activeCitation} onClose={() => setActiveCitation(null)} />}
    </div>
  );
};
