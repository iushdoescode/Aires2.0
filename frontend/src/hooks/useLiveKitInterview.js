import { useCallback, useEffect, useRef, useState } from 'react'
import { Room, RoomEvent, Track } from 'livekit-client'
import { getLivekitToken } from '../api'

const encoder = new TextEncoder()
const decoder = new TextDecoder()

// Joins the interview's LiveKit room, plays the interviewer agent's voice and relays its events.
// onEvent receives { type: 'question', index } | { type: 'line', who, text } | { type: 'done' }
export default function useLiveKitInterview({ interviewId, enabled, onEvent }) {
  const [status, setStatus] = useState('idle') // idle | connecting | connected | error
  const [agentState, setAgentState] = useState('initializing') // listening | thinking | speaking
  const [micOn, setMicOn] = useState(true)
  const [error, setError] = useState('')
  const roomRef = useRef(null)
  const audioEls = useRef(new Set())
  const onEventRef = useRef(onEvent)
  onEventRef.current = onEvent

  useEffect(() => {
    if (!enabled || !interviewId) return
    let cancelled = false
    const room = new Room({ adaptiveStream: true, dynacast: true })
    roomRef.current = room

    room.on(RoomEvent.TrackSubscribed, (track) => {
      if (track.kind !== Track.Kind.Audio) return
      const el = track.attach()
      audioEls.current.add(el)
      document.body.appendChild(el)
    })
    room.on(RoomEvent.TrackUnsubscribed, (track) => {
      track.detach().forEach((el) => { audioEls.current.delete(el); el.remove() })
    })
    room.on(RoomEvent.DataReceived, (payload, _participant, _kind, topic) => {
      if (topic !== 'interview') return
      try { onEventRef.current?.(JSON.parse(decoder.decode(payload))) } catch { /* ignore malformed */ }
    })
    room.on(RoomEvent.ParticipantAttributesChanged, (changed) => {
      if (changed['lk.agent.state']) setAgentState(changed['lk.agent.state'])
    })
    room.on(RoomEvent.Disconnected, () => !cancelled && setStatus((s) => (s === 'connected' ? 'idle' : s)))

    ;(async () => {
      setStatus('connecting')
      try {
        const { url, token } = await getLivekitToken(interviewId)
        if (cancelled) return
        await room.connect(url, token)
        await room.localParticipant.setMicrophoneEnabled(true)
        if (!cancelled) setStatus('connected')
      } catch (e) {
        if (!cancelled) { setError(e.message || 'Couldn’t join the interview room.'); setStatus('error') }
      }
    })()

    return () => {
      cancelled = true
      room.disconnect()
      audioEls.current.forEach((el) => el.remove())
      audioEls.current.clear()
      roomRef.current = null
    }
  }, [enabled, interviewId])

  const sendControl = useCallback((action) => {
    roomRef.current?.localParticipant.publishData(encoder.encode(JSON.stringify({ action })), { reliable: true, topic: 'interview-control' })
  }, [])

  const setMic = useCallback(async (on) => {
    await roomRef.current?.localParticipant.setMicrophoneEnabled(on)
    setMicOn(on)
  }, [])

  // Mutes the interviewer's voice on this device only
  const setSpeakerMuted = useCallback((muted) => {
    audioEls.current.forEach((el) => { el.muted = muted })
  }, [])

  // Typed answers go to the agent as chat input
  const sendText = useCallback((text) => roomRef.current?.localParticipant.sendText(text, { topic: 'lk.chat' }), [])

  const disconnect = useCallback(() => roomRef.current?.disconnect(), [])

  return { status, agentState, micOn, error, sendControl, setMic, setSpeakerMuted, sendText, disconnect }
}
