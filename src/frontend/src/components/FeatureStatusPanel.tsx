import React, { useEffect, useState } from 'react';
import { api } from '../api/client';
import { FeatureDiagnosticsResponse } from '../types';
import { CheckCircle2, RefreshCw, Server, XCircle } from 'lucide-react';

export const FeatureStatusPanel: React.FC = () => {
  const [diag, setDiag] = useState<FeatureDiagnosticsResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadDiagnostics = async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await api.getFeatureDiagnostics();
      setDiag(res);
    } catch (err: any) {
      setError(err.message || 'Failed to load feature diagnostics');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadDiagnostics();
  }, []);

  return (
    <div data-testid="feature-status-panel" className="space-y-5">
      <div className="bg-slate-900/80 border border-slate-800 rounded-2xl p-5 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-base font-bold text-white flex items-center space-x-2">
            <Server className="w-5 h-5 text-emerald-400" />
            <span>Developer &amp; Admin Feature Registry &amp; Diagnostics</span>
          </h2>
          <p className="text-xs text-slate-400 mt-0.5">
            Live verification of registered API routes, SQLite migrations, parsers, and optional model/OCR/STT providers.
          </p>
        </div>
        <button
          onClick={loadDiagnostics}
          disabled={loading}
          className="inline-flex items-center space-x-1.5 px-3 py-1.5 rounded-xl bg-slate-800 hover:bg-slate-700 text-xs text-white focus-visible:ring-2 focus-visible:ring-emerald-400"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
          <span>Refresh Check</span>
        </button>
      </div>

      {error && (
        <div className="p-3 rounded-xl bg-red-950/50 border border-red-800 text-xs text-red-200 flex items-center justify-between">
          <span>{error}</span>
          <button onClick={loadDiagnostics} className="underline">Retry</button>
        </div>
      )}

      {diag && (
        <>
          <div className="grid grid-cols-1 md:grid-cols-3 gap-3 text-xs">
            <div className="bg-slate-900/80 border border-slate-800 rounded-xl p-4">
              <div className="text-slate-400">Overall Health</div>
              <div className="text-base font-bold text-emerald-400 uppercase mt-0.5">{diag.overall_status}</div>
            </div>
            <div className="bg-slate-900/80 border border-slate-800 rounded-xl p-4">
              <div className="text-slate-400">Central Actions Registered</div>
              <div className="text-base font-bold text-white mt-0.5">{diag.registered_actions_count}</div>
            </div>
            <div className="bg-slate-900/80 border border-slate-800 rounded-xl p-4">
              <div className="text-slate-400">Last Checked</div>
              <div className="text-xs font-mono text-slate-200 mt-1">{diag.checked_at}</div>
            </div>
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
            <div className="bg-slate-900/80 border border-slate-800 rounded-2xl p-5 space-y-2.5">
              <h3 className="text-xs font-bold uppercase tracking-wider text-slate-400">Feature Registry</h3>
              {diag.features.map((f) => (
                <div key={f.id} className="flex items-center justify-between text-xs bg-slate-950 border border-slate-800 rounded-xl px-3 py-2">
                  <div>
                    <div className="text-white font-semibold">{f.name}</div>
                    <div className="text-[10px] font-mono text-slate-500">{f.required_route}</div>
                  </div>
                  <span className={`inline-flex items-center space-x-1 text-[11px] font-semibold ${f.status === 'active' ? 'text-emerald-400' : 'text-red-400'}`}>
                    {f.status === 'active' ? <CheckCircle2 className="w-3.5 h-3.5" /> : <XCircle className="w-3.5 h-3.5" />}
                    <span>{f.status}</span>
                  </span>
                </div>
              ))}
            </div>

            <div className="bg-slate-900/80 border border-slate-800 rounded-2xl p-5 space-y-2.5 h-fit">
              <h3 className="text-xs font-bold uppercase tracking-wider text-slate-400">Runtime &amp; Provider Dependencies</h3>
              {Object.entries(diag.providers).map(([key, info]) => (
                <div key={key} className="text-xs bg-slate-950 border border-slate-800 rounded-xl px-3 py-2 flex items-center justify-between gap-2">
                  <span className="font-mono text-slate-300">{key}</span>
                  <span className="text-slate-400 text-right">{info.status}{info.migrations_applied !== undefined ? ` (${info.migrations_applied} migrations)` : ''}</span>
                </div>
              ))}
            </div>
          </div>

          {(diag.index_status || diag.telemetry || diag.security) && (
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
              {diag.index_status && (
                <div className="bg-slate-900/80 border border-slate-800 rounded-2xl p-5 space-y-2">
                  <h3 className="text-xs font-bold uppercase tracking-wider text-slate-400">Index &amp; Cache Status</h3>
                  <div className="grid grid-cols-2 gap-2 text-xs">
                    {Object.entries(diag.index_status).map(([k, v]) => (
                      <div key={k} className="bg-slate-950 border border-slate-800 rounded-lg px-3 py-1.5 flex justify-between">
                        <span className="text-slate-400">{k}</span>
                        <span className="font-mono text-slate-200">{v}</span>
                      </div>
                    ))}
                    {diag.cache && (
                      <div className="bg-slate-950 border border-slate-800 rounded-lg px-3 py-1.5 flex justify-between">
                        <span className="text-slate-400">cache_entries</span>
                        <span className="font-mono text-slate-200">{diag.cache.entries}/{diag.cache.max_entries}</span>
                      </div>
                    )}
                  </div>
                </div>
              )}

              {diag.telemetry && (
                <div className="bg-slate-900/80 border border-slate-800 rounded-2xl p-5 space-y-2">
                  <h3 className="text-xs font-bold uppercase tracking-wider text-slate-400">Observability Counters &amp; Failed Jobs</h3>
                  <div className="grid grid-cols-2 gap-2 text-xs">
                    {Object.entries(diag.telemetry.counters).map(([k, v]) => (
                      <div key={k} className="bg-slate-950 border border-slate-800 rounded-lg px-3 py-1.5 flex justify-between">
                        <span className="text-slate-400">{k}</span>
                        <span className="font-mono text-slate-200">{v}</span>
                      </div>
                    ))}
                  </div>
                  {diag.latest_failed_jobs && diag.latest_failed_jobs.length > 0 && (
                    <div className="pt-2 space-y-1 text-[11px]">
                      {diag.latest_failed_jobs.map((fj) => (
                        <div key={fj.job_id} className="bg-rose-950/40 border border-rose-800/60 rounded-lg px-2.5 py-1.5 text-rose-200">
                          [{fj.job_type}] {fj.error_code}: {fj.error_message}
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              )}
            </div>
          )}
        </>
      )}
    </div>
  );
};
