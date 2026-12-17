import { useEffect, useRef, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import {
  ResponsiveContainer,
  LineChart,
  Line,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  PieChart,
  Pie,
  Cell,
  Legend,
} from 'recharts'
import { usePms } from '../../../pms/data/usePms'
import { useI18n } from '../../../../shared/i18n/useI18n.js'
import './AdminMetrics.css'

const colors = { passed: '#18865e', failed: '#c43d45', partial: '#bf8b18', not_verified: '#8d9bad' }
const units = { percent: '%', ms: 'ms', seconds: 's', score: '/100', count: '' }

function MeasurementImport({ requestSystem, refresh, catalog }) {
  const { t } = useI18n()
  const [raw, setRaw] = useState('')
  const [busy, setBusy] = useState(false)
  const [notice, setNotice] = useState('')
  const saving = useRef(false)
  let rows = []
  try {
    const parsed = JSON.parse(raw)
    if (
      Array.isArray(parsed) &&
      parsed.length <= 22 &&
      parsed.every(
        (row) =>
          catalog.some((m) => m.code === row?.metricCode && m.unit === row.unit) &&
          typeof row.runId === 'string' &&
          typeof row.evidence?.note === 'string' &&
          ['passed', 'partial', 'failed', 'not_verified'].includes(row.status) &&
          (row.value === null || Number.isFinite(row.value)),
      )
    )
      rows = parsed
  } catch {
    // Show validation feedback only after the user starts entering JSON.
  }
  async function save() {
    if (saving.current || !rows.length) return
    saving.current = true
    setBusy(true)
    setNotice('')
    let done = 0
    try {
      for (const row of rows) {
        await requestSystem('/api/admin/metrics', { method: 'POST', body: row })
        done++
      }
      setRaw('')
      setNotice(t('metrics.saved') + ' ' + done)
    } catch (e) {
      setRaw(JSON.stringify(rows.slice(done)))
      setNotice(t('metrics.saved') + ' ' + done + ' · ' + e.message)
    } finally {
      saving.current = false
      setBusy(false)
      if (done) refresh()
    }
  }
  return (
    <details className="metric-import">
      <summary>{t('metrics.import')}</summary>
      <p>{t('metrics.importHelp')}</p>
      <textarea
        aria-label={t('metrics.import')}
        rows={4}
        maxLength={150000}
        spellCheck={false}
        value={raw}
        disabled={busy}
        onChange={(e) => {
          setRaw(e.target.value)
          setNotice('')
        }}
      />
      {raw.trim() && !rows.length && <p role="alert">{t('metrics.invalid')}</p>}
      {rows.map((row, i) => (
        <p key={i}>
          <strong>
            {row.metricCode} · {row.runId} · {t('metrics.' + row.status)} · {row.value ?? '—'}{' '}
            {units[row.unit]}
          </strong>
          <br />
          {row.evidence.note}
        </p>
      ))}
      <button type="button" disabled={!rows.length || busy} onClick={save}>
        {t('metrics.store')} ({rows.length})
      </button>
      <p role="status">{notice}</p>
    </details>
  )
}

export default function AdminMetrics() {
  const { requestSystem, user } = usePms()
  const { t } = useI18n()
  const [params, setParams] = useSearchParams()
  const code = params.get('metric') || 'M04',
    environment = params.get('environment') || ''
  const [data, setData] = useState(null),
    [error, setError] = useState(''),
    [loading, setLoading] = useState(true)
  const [version, setVersion] = useState(0)
  useEffect(() => {
    const abort = new AbortController()
    requestSystem('/api/admin/metrics?' + new URLSearchParams({ metricCode: code, environment }), {
      signal: abort.signal,
    })
      .then((result) => {
        if (!abort.signal.aborted) {
          setData(result)
          setError('')
          setLoading(false)
        }
      })
      .catch((e) => {
        if (!abort.signal.aborted) {
          setError(e.message)
          setLoading(false)
        }
      })
    return () => abort.abort()
  }, [requestSystem, code, environment, version])
  const current = data?.selectedMetric === code ? data : null
  const metric = current?.catalog.find((m) => m.code === code)
  const series =
    current?.history.map((item) => ({
      ...item,
      label: new Date(item.measuredAt).toLocaleString(),
    })) || []
  const distribution = current
    ? Object.entries(current.summary).map(([status, value]) => ({
        name: t(`metrics.${status}`),
        value,
        status,
      }))
    : []
  function filter(key, value) {
    const next = new URLSearchParams(params)
    if (value) next.set(key, value)
    else next.delete(key)
    setParams(next)
    setLoading(true)
    setData(null)
  }
  return (
    <section className="manager-metrics">
      <header>
        <div>
          <h1>{t('metrics.title')}</h1>
          <p>{t('metrics.description')}</p>
        </div>
        <button
          type="button"
          disabled={loading}
          onClick={() => {
            setLoading(true)
            setVersion((v) => v + 1)
          }}
        >
          {t('metrics.refresh')}
        </button>
      </header>
      {error && <p role="alert">{error}</p>}
      {user?.globalRole === 'SUPER_ADMIN' && current && (
        <MeasurementImport
          catalog={current.catalog}
          requestSystem={requestSystem}
          refresh={() => setVersion((v) => v + 1)}
        />
      )}
      <div className="manager-metric-filters">
        <label>
          {t('metrics.metric')}
          <select value={code} onChange={(e) => filter('metric', e.target.value)}>
            {(data?.catalog || [{ code, name: code }]).map((m) => (
              <option key={m.code} value={m.code}>
                {m.code} · {m.name}
              </option>
            ))}
          </select>
        </label>
        <label>
          {t('metrics.environment')}
          <select value={environment} onChange={(e) => filter('environment', e.target.value)}>
            <option value="">{t('metrics.allEnvironments')}</option>
            {(data?.environments || (environment ? [environment] : [])).map((item) => (
              <option key={item}>{item}</option>
            ))}
          </select>
        </label>
      </div>
      {loading && <p role="status">{t('common.loading')}</p>}
      {current && (
        <>
          <div className="manager-metric-cards">
            {distribution.map((item) => (
              <article key={item.status}>
                <strong style={{ color: colors[item.status] }}>{item.value}</strong>
                <span>{item.name}</span>
              </article>
            ))}
          </div>
          <div className="manager-metric-charts">
            <article>
              <h2>
                {t('metrics.history')} · {code}
              </h2>
              <p>{metric?.target}</p>
              {series.some((item) => item.value !== null) ? (
                <div aria-label={t('metrics.lineChart')} role="img">
                  <ResponsiveContainer width="100%" height={280}>
                    <LineChart data={series} margin={{ top: 15, right: 20, bottom: 20, left: 10 }}>
                      <CartesianGrid strokeDasharray="3 3" />
                      <XAxis dataKey="label" hide />
                      <YAxis unit={units[metric?.unit] ?? metric?.unit ?? ''} />
                      <Tooltip />
                      <Line
                        type="linear"
                        dataKey="value"
                        name={metric?.name}
                        stroke="#0877c4"
                        strokeWidth={2}
                        dot={{ r: 5 }}
                        connectNulls={false}
                        isAnimationActive={false}
                      />
                    </LineChart>
                  </ResponsiveContainer>
                </div>
              ) : (
                <p>{t('metrics.noMeasurements')}</p>
              )}
            </article>
            <article>
              <h2>{t('metrics.latestStatus')}</h2>
              <div aria-label={t('metrics.circleChart')} role="img">
                <ResponsiveContainer width="100%" height={280}>
                  <PieChart>
                    <Pie
                      data={distribution}
                      dataKey="value"
                      nameKey="name"
                      innerRadius={55}
                      outerRadius={90}
                      isAnimationActive={false}
                    >
                      {distribution.map((item) => (
                        <Cell key={item.status} fill={colors[item.status]} />
                      ))}
                    </Pie>
                    <Tooltip />
                    <Legend />
                  </PieChart>
                </ResponsiveContainer>
              </div>
            </article>
          </div>
          <h2>{t('metrics.observations')}</h2>
          <div className="manager-metric-table">
            <table>
              <thead>
                <tr>
                  <th>{t('metrics.time')}</th>
                  <th>{t('metrics.run')}</th>
                  <th>{t('metrics.value')}</th>
                  <th>{t('metrics.status')}</th>
                  <th>{t('metrics.evidence')}</th>
                </tr>
              </thead>
              <tbody>
                {[...current.history].reverse().map((item) => (
                  <tr key={item.id}>
                    <td>{new Date(item.measuredAt).toLocaleString()}</td>
                    <td>
                      {item.runId}
                      <br />
                      <small>{item.environment}</small>
                    </td>
                    <td>
                      {item.value ?? '—'} {units[item.unit] ?? item.unit}
                      <br />
                      <small>
                        {item.passed}/{item.total}
                      </small>
                    </td>
                    <td>{t(`metrics.${item.status}`)}</td>
                    <td>
                      <details>
                        <summary>
                          {item.evidence.kind} · {item.evidence.sha256.slice(0, 12)}
                        </summary>
                        <p>{item.evidence.note}</p>
                        {item.evidence.limitations.map((line, index) => (
                          <p key={index}>{line}</p>
                        ))}
                        <code>{item.evidence.sha256}</code>
                      </details>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <h2>{t('metrics.catalog')}</h2>
          <div className="manager-metric-table">
            <table>
              <thead>
                <tr>
                  <th>{t('metrics.metric')}</th>
                  <th>{t('metrics.target')}</th>
                  <th>{t('metrics.status')}</th>
                </tr>
              </thead>
              <tbody>
                {current.catalog.map((item) => {
                  const latest = current.latest.find((row) => row.metricCode === item.code)
                  return (
                    <tr key={item.code}>
                      <td>
                        <button type="button" onClick={() => filter('metric', item.code)}>
                          {item.code} · {item.name}
                        </button>
                      </td>
                      <td>{item.target}</td>
                      <td>{t(`metrics.${latest?.status || 'not_verified'}`)}</td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        </>
      )}
    </section>
  )
}
