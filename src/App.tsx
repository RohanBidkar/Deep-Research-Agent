import { useMemo, useState } from 'react'
import type { FormEvent } from 'react'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { Prism as SyntaxHighlighter } from 'react-syntax-highlighter'
import { oneDark } from 'react-syntax-highlighter/dist/esm/styles/prism'
import './App.css'

type ResearchResponse = {
  topic: string
  report_markdown: string
  sources: string[]
  research_plan: string[]
  source_assessments: SourceAssessment[]
  evidence_matrix: EvidenceRow[]
  quality_checks: QualityChecks
  generated_at: string
}

type SourceAssessment = {
  url: string
  domain: string
  score: number
  label: 'High' | 'Medium' | 'Low' | string
  reason: string
}

type EvidenceRow = {
  claim: string
  evidence: string
  source: string
}

type QualityChecks = {
  word_count: number
  source_count: number
  has_evidence_matrix: boolean
  flags: string[]
}

type HistoryItem = {
  topic: string
  generated_at: string
}

type ProgressEventPayload = {
  percent?: number
  message?: string
}

type StreamDonePayload = ResearchResponse

const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL ?? '').replace(/\/$/, '')

function App() {
  const [topic, setTopic] = useState('')
  const [objectives, setObjectives] = useState('')
  const [isLoading, setIsLoading] = useState(false)
  const [isDownloading, setIsDownloading] = useState(false)
  const [error, setError] = useState('')
  const [result, setResult] = useState<ResearchResponse | null>(null)
  const [history, setHistory] = useState<HistoryItem[]>(() => {
    const raw = localStorage.getItem('research_history_v1')
    if (!raw) {
      return []
    }
    try {
      return JSON.parse(raw) as HistoryItem[]
    } catch {
      return []
    }
  })
  const [progressPercent, setProgressPercent] = useState(0)
  const [progressLogs, setProgressLogs] = useState<string[]>([])

  const generatedDate = useMemo(() => {
    if (!result?.generated_at) {
      return ''
    }
    return new Date(result.generated_at).toLocaleString()
  }, [result?.generated_at])

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    setError('')
    setIsLoading(true)
    setProgressPercent(3)
    setProgressLogs(['Initializing deep research...'])

    try {
      const response = await fetch(`${API_BASE_URL}/api/research/stream`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({
          topic,
          objectives,
        }),
      })

      if (!response.ok) {
        const message = await response.text()
        throw new Error(message || 'Research request failed')
      }

      if (!response.body) {
        throw new Error('Streaming response body is missing')
      }

      const reader = response.body.getReader()
      const decoder = new TextDecoder()
      let sseBuffer = ''

      while (true) {
        const { value, done } = await reader.read()
        if (done) {
          break
        }

        sseBuffer += decoder.decode(value, { stream: true })
        let boundaryIndex = sseBuffer.indexOf('\n\n')

        while (boundaryIndex !== -1) {
          const block = sseBuffer.slice(0, boundaryIndex).trim()
          sseBuffer = sseBuffer.slice(boundaryIndex + 2)
          boundaryIndex = sseBuffer.indexOf('\n\n')

          if (!block) {
            continue
          }

          let eventName = 'message'
          let rawData = ''

          for (const line of block.split('\n')) {
            if (line.startsWith('event:')) {
              eventName = line.slice(6).trim()
            } else if (line.startsWith('data:')) {
              rawData += line.slice(5).trim()
            }
          }

          const payload = rawData ? (JSON.parse(rawData) as Record<string, unknown>) : {}

          if (eventName === 'progress') {
            const progressPayload = payload as ProgressEventPayload
            if (typeof progressPayload.percent === 'number') {
              setProgressPercent(Math.max(0, Math.min(99, progressPayload.percent)))
            }
            if (typeof progressPayload.message === 'string') {
              const progressMessage = progressPayload.message
              setProgressLogs((prev) => [...prev, progressMessage].slice(-12))
            }
            continue
          }

          if (eventName === 'done') {
            setProgressPercent(100)
            setProgressLogs((prev) => [...prev, 'Research complete.'])
            const finalResult = payload as StreamDonePayload
            setResult(finalResult)
            setHistory((prev) => {
              const next = [
                { topic: finalResult.topic, generated_at: finalResult.generated_at },
                ...prev,
              ].slice(0, 8)
              localStorage.setItem('research_history_v1', JSON.stringify(next))
              return next
            })
            continue
          }

          if (eventName === 'error') {
            throw new Error(
              typeof payload.message === 'string' ? payload.message : 'Research failed',
            )
          }
        }
      }
    } catch (requestError) {
      const message =
        requestError instanceof Error ? requestError.message : 'Something went wrong'
      setError(message)
    } finally {
      setIsLoading(false)
    }
  }

  const handleDownloadPdf = async () => {
    if (!result) {
      return
    }
    setError('')
    setIsDownloading(true)

    try {
      const response = await fetch(`${API_BASE_URL}/api/research/pdf`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({
          title: `Research Report - ${result.topic}`,
          report_markdown: result.report_markdown,
        }),
      })

      if (!response.ok) {
        const message = await response.text()
        throw new Error(message || 'PDF generation failed')
      }

      const blob = await response.blob()
      const url = window.URL.createObjectURL(blob)
      const anchor = document.createElement('a')
      anchor.href = url
      anchor.download = `${result.topic.toLowerCase().replace(/\s+/g, '-')}-report.pdf`
      document.body.appendChild(anchor)
      anchor.click()
      anchor.remove()
      window.URL.revokeObjectURL(url)
    } catch (requestError) {
      const message =
        requestError instanceof Error ? requestError.message : 'Something went wrong'
      setError(message)
    } finally {
      setIsDownloading(false)
    }
  }

  return (
    <main className="page">
      <section className="hero">
        <p className="eyebrow">LangChain + Groq + FastAPI</p>
        <h1>Deep Research Agent</h1>
        <p className="subtitle">
          Run multi-step research, generate a structured report, and export it as PDF.
        </p>
      </section>

      <section className="panel">
        <form onSubmit={handleSubmit} className="research-form">
          <label>
            Topic
            <input
              value={topic}
              onChange={(event) => setTopic(event.target.value)}
              placeholder="Example: State of edge AI in healthcare"
              required
            />
          </label>

          <label>
            Objectives
            <textarea
              value={objectives}
              onChange={(event) => setObjectives(event.target.value)}
              placeholder="What questions should the agent answer?"
              rows={4}
            />
          </label>

          <button type="submit" disabled={isLoading}>
            {isLoading ? 'Researching...' : 'Run Deep Research'}
          </button>
        </form>

        {error && <p className="error">{error}</p>}
      </section>

      {result && (
        <section className="panel report-panel">
          <div className="report-header">
            <div>
              <h2>{result.topic}</h2>
              <p>Generated: {generatedDate}</p>
            </div>
            <button onClick={handleDownloadPdf} disabled={isDownloading}>
              {isDownloading ? 'Building PDF...' : 'Download PDF'}
            </button>
          </div>

          <article className="report-content">
            <ReactMarkdown
              remarkPlugins={[remarkGfm]}
              components={{
                code(props) {
                  const { children, className } = props
                  const matched = /language-(\w+)/.exec(className || '')
                  if (!matched) {
                    return <code className="inline-code">{children}</code>
                  }
                  return (
                    <SyntaxHighlighter
                      language={matched[1]}
                      style={oneDark}
                      customStyle={{
                        margin: '0.8rem 0',
                        borderRadius: '10px',
                        background: '#0a0a0a',
                      }}
                    >
                      {String(children).replace(/\n$/, '')}
                    </SyntaxHighlighter>
                  )
                },
              }}
            >
              {result.report_markdown}
            </ReactMarkdown>
          </article>

          <div className="insight-grid">
            <section className="mini-panel">
              <h3>Research Plan</h3>
              <ul>
                {result.research_plan.map((item) => (
                  <li key={item}>{item}</li>
                ))}
              </ul>
            </section>

            <section className="mini-panel">
              <h3>Quality Checks</h3>
              <p>Words: {result.quality_checks.word_count}</p>
              <p>Sources: {result.quality_checks.source_count}</p>
              <p>
                Evidence Matrix:{' '}
                {result.quality_checks.has_evidence_matrix ? 'Detected' : 'Not detected'}
              </p>
              {result.quality_checks.flags.length > 0 && (
                <ul>
                  {result.quality_checks.flags.map((flag) => (
                    <li key={flag}>{flag}</li>
                  ))}
                </ul>
              )}
            </section>
          </div>

          {result.evidence_matrix.length > 0 && (
            <section className="mini-panel">
              <h3>Evidence Matrix</h3>
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>Claim</th>
                      <th>Evidence</th>
                      <th>Source</th>
                    </tr>
                  </thead>
                  <tbody>
                    {result.evidence_matrix.map((row, index) => (
                      <tr key={`${row.claim}-${index}`}>
                        <td>{row.claim}</td>
                        <td>{row.evidence}</td>
                        <td>{row.source}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
          )}

          {result.source_assessments.length > 0 && (
            <section className="mini-panel">
              <h3>Source Reliability</h3>
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>Domain</th>
                      <th>Score</th>
                      <th>Label</th>
                      <th>Reason</th>
                    </tr>
                  </thead>
                  <tbody>
                    {result.source_assessments.map((item) => (
                      <tr key={item.url}>
                        <td>{item.domain}</td>
                        <td>{item.score}</td>
                        <td>{item.label}</td>
                        <td>{item.reason}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
          )}

          {result.sources.length > 0 && (
            <div className="sources">
              <h3>Sources</h3>
              <ul>
                {result.sources.map((source) => (
                  <li key={source}>
                    <a href={source} target="_blank" rel="noreferrer">
                      {source}
                    </a>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </section>
      )}

      {history.length > 0 && (
        <section className="panel">
          <h3>Recent Research</h3>
          <ul className="history-list">
            {history.map((item) => (
              <li key={`${item.topic}-${item.generated_at}`}>
                <span>{item.topic}</span>
                <time>{new Date(item.generated_at).toLocaleString()}</time>
              </li>
            ))}
          </ul>
        </section>
      )}

      {isLoading && (
        <div className="progress-overlay">
          <div className="progress-modal">
            <h3>Deep Research In Progress</h3>
            <div className="progress-track">
              <div className="progress-fill" style={{ width: `${progressPercent}%` }} />
            </div>
            <p className="progress-percent">{progressPercent}%</p>
            <div className="progress-log-list">
              {progressLogs.map((entry, index) => (
                <p key={`${index}-${entry}`}>{entry}</p>
              ))}
            </div>
          </div>
        </div>
      )}
    </main>
  )
}

export default App
