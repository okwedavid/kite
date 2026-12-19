import { createContext, useCallback, useContext, useEffect, useRef, useState, type ComponentProps, type ReactNode } from 'react'
import { api, apiStream } from './api'
import type { MessageRenderer } from './message-renderer'

type Id = string | number
export type ChatContext = { signal_id?: Id; brief_id?: Id; simulation_id?: Id }
export type Reply = ComponentProps<typeof MessageRenderer>['reply']
type Message = { id: string; question: string; reply?: Reply | null; context?: ChatContext | null; created_at: string }
type Turn = Message & { error?: string }
const tokenKey = 'kite.conversation.token'

function isReply(value: unknown): value is Reply {
  if (typeof value !== 'object' || value == null) return false
  const reply = value as Partial<Reply>
  return typeof reply.answer === 'string' && Array.isArray(reply.citations) && Array.isArray(reply.suggestions)
}

function sessionToken() {
  const stored = localStorage.getItem(tokenKey)
  if (stored && /^[0-9a-f]{64}$/.test(stored)) return stored
  const token = Array.from(crypto.getRandomValues(new Uint8Array(32)), byte => byte.toString(16).padStart(2, '0')).join('')
  localStorage.setItem(tokenKey, token)
  return token
}

function updateTurns(turns: Turn[], turn: Turn) {
  return turns.some(item => item.id === turn.id) ? turns.map(item => item.id === turn.id ? turn : item) : [...turns, turn]
}

function useTurnState(persistent: boolean) {
  const [turns, setTurns] = useState<Turn[]>([])
  const [stream, setStream] = useState<{ id: string; text: string }>()
  const [draft, setDraft] = useState('')
  const [history, setHistory] = useState<{ loading: boolean; error?: string }>({ loading: persistent })
  const [revision, setRevision] = useState(0)
  const active = useRef<AbortController | null>(null)
  useEffect(() => () => { active.current?.abort(); active.current = null }, [])

  useEffect(() => {
    if (!persistent) return
    const controller = new AbortController()
    async function restore() {
      try {
        const { messages } = await api<{ messages: Message[] }>('/conversation', { headers: { Authorization: `Bearer ${sessionToken()}` }, signal: controller.signal })
        if (controller.signal.aborted) return
        if (!Array.isArray(messages) || messages.some(turn => !turn || typeof turn.id !== 'string' || typeof turn.question !== 'string' || (turn.reply != null && !isReply(turn.reply)))) throw new Error('Invalid conversation history.')
        setTurns(current => {
          const merged = new Map(messages.map(turn => [turn.id, turn]))
          for (const turn of current) {
            if (turn.reply || !merged.get(turn.id)?.reply) merged.set(turn.id, turn)
          }
          return [...merged.values()]
        })
        setHistory({ loading: false })
      } catch {
        if (!controller.signal.aborted) setHistory({ loading: false, error: 'Could not load conversation history.' })
      }
    }
    void restore()
    return () => controller.abort()
  }, [persistent, revision])

  const reload = useCallback(() => { setHistory({ loading: true }); setRevision(value => value + 1) }, [])

  function send(question: string, context: ChatContext, retry?: Turn) {
    const text = question.trim()
    if (!text || active.current || history.loading) return false
    const turn = retry ?? { id: crypto.randomUUID(), question: text, context, created_at: new Date().toISOString() }
    const controller = new AbortController()
    active.current = controller
    setTurns(current => updateTurns(current, { ...turn, error: undefined }))
    setStream({ id: turn.id, text: '' })
    if (!retry) setDraft('')
    async function answer() {
      try {
        const { signal_id, brief_id, simulation_id } = turn.context ?? {}
        const message = await apiStream<Message | Reply>(persistent ? '/conversation' : '/chat/stream', {
          method: 'POST',
          headers: persistent ? { Authorization: `Bearer ${sessionToken()}` } : undefined,
          body: JSON.stringify({ ...(persistent ? { id: turn.id } : {}), question: turn.question, signal_id, brief_id, simulation_id }),
          signal: controller.signal,
        }, delta => {
          if (!controller.signal.aborted) setStream(previous => previous?.id === turn.id ? { ...previous, text: previous.text + delta } : previous)
        })
        if (controller.signal.aborted) return
        if (typeof message !== 'object' || (persistent && (!('id' in message) || message.id !== turn.id))) throw new Error('No answer was received. Please try again.')
        const reply = 'answer' in message ? message : message.reply
        if (!isReply(reply)) throw new Error('No answer was received. Please try again.')
        const saved = 'id' in message ? message : undefined
        setTurns(current => updateTurns(current, { ...turn, context: saved?.context ?? turn.context, created_at: saved?.created_at ?? turn.created_at, reply, error: undefined }))
      } catch (cause) {
        if (!controller.signal.aborted) setTurns(current => updateTurns(current, { ...turn, error: cause instanceof Error ? cause.message : 'Could not get an answer. Please try again.' }))
      } finally {
        if (!controller.signal.aborted) { active.current = null; setStream(undefined) }
      }
    }
    void answer()
    return true
  }

  return { turns, stream, draft, setDraft, send, history, reload }
}

export type Conversation = ReturnType<typeof useTurnState>
const ConversationContext = createContext<Conversation | null>(null)

export function ConversationProvider({ children }: { children: ReactNode }) {
  const conversation = useTurnState(true)
  return <ConversationContext.Provider value={conversation}>{children}</ConversationContext.Provider>
}

export function useConversation() {
  const conversation = useContext(ConversationContext)
  if (!conversation) throw new Error('Workspace chat requires a ConversationProvider.')
  return conversation
}

export function useScopedConversation() {
  return useTurnState(false)
}
