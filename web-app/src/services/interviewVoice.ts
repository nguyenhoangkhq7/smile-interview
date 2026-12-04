import axiosClient from '@/lib/axiosClient';
import { API_BASE_URL } from '@/lib/axiosClient';
import { expireSession, getTokenExpiresAt } from '@/lib/authSession';
import { useAuthStore } from '@/store/authStore';
import type { InputNotice } from '@/services/evidenceInterview';

export interface VoiceConfig {
  enabled: boolean; stt_model: string; tts_model: string; voice: string;
  format: 'pcm' | 'mp3'; sample_rate: number; language: string;
  avatar: { provider: 'simli'; configured: boolean; sample_rate: 16000 };
}
export interface VoiceTurn { turn_id: string; expected_state_version: number }
interface VoiceSpeechTurn extends VoiceTurn { clarification?: boolean }
export type VoiceAckKind = 'ANSWER_ACK_1' | 'ANSWER_ACK_2' | 'ANSWER_ACK_3' | 'INTRO_ACK' | InputNotice;
export interface RecognitionResult {
  text: string; phase: 'preview' | 'final'; alternative_text?: string;
  review_required: boolean; verification: 'not_requested' | 'agreed' | 'disagreed' | 'unavailable';
}
const path = (id: string) => `/api/v2/sessions/${encodeURIComponent(id)}/interview/voice`;

export const interviewVoice = {
  async config(id: string): Promise<VoiceConfig> {
    return (await axiosClient.get<VoiceConfig>(`${path(id)}/config`)).data;
  },
  async transcribe(id: string, turn: VoiceTurn, audio: string, signal: AbortSignal,
    phase: 'preview' | 'final' = 'final'): Promise<RecognitionResult> {
    const { data } = await axiosClient.post<RecognitionResult>(`${path(id)}/transcribe`,
      { ...turn, audio, phase }, { signal, timeout: 115000 });
    if (typeof data.text !== 'string' || data.phase !== phase || typeof data.review_required !== 'boolean') {
      throw new Error('Máy chủ trả về bản nhận diện không hợp lệ. Hãy cập nhật dịch vụ giọng nói.');
    }
    return data;
  },
  async avatarSession(id: string, turn: VoiceTurn, signal: AbortSignal): Promise<string> {
    const { data } = await axiosClient.post<{ session_token: string }>(`${path(id)}/avatar-session`, turn,
      { signal, timeout: 30000 });
    return data.session_token;
  },
  async speech(id: string, turn: VoiceSpeechTurn, signal: AbortSignal, skipFeedback = false): Promise<Response> {
    const token = useAuthStore.getState().token;
    if (!token || (getTokenExpiresAt(token) ?? 0) <= Date.now()) {
      if (token) expireSession(token);
      throw new Error('Phiên đăng nhập đã hết hạn.');
    }
    const payload = skipFeedback ? { ...turn, skip_feedback: true } : turn;
    const response = await fetch(`${API_BASE_URL}${path(id)}/speech`, {
      method: 'POST', headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` },
      body: JSON.stringify(payload), signal, cache: 'no-store',
    });
    if (response.status === 401) expireSession(token);
    if (!response.ok) {
      const error = await response.json().catch(() => ({}));
      throw new Error(error.message || error.detail || 'Không thể phát câu hỏi. Hãy thử lại.');
    }
    return response;
  },
  async feedbackSpeech(id: string, turnId: string, signal: AbortSignal): Promise<Response> {
    const token = useAuthStore.getState().token;
    if (!token || (getTokenExpiresAt(token) ?? 0) <= Date.now()) {
      if (token) expireSession(token);
      throw new Error('Phiên đăng nhập đã hết hạn.');
    }
    const response = await fetch(`${API_BASE_URL}${path(id)}/feedback-speech`, {
      method: 'POST', headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` },
      body: JSON.stringify({ turn_id: turnId }), signal, cache: 'no-store',
    });
    if (response.status === 401) expireSession(token);
    if (!response.ok) {
      const error = await response.json().catch(() => ({}));
      throw new Error(error.message || error.detail || 'Không thể phát nhận xét.');
    }
    return response;
  },
  async ack(id: string, kind: VoiceAckKind, signal: AbortSignal): Promise<Response> {
    const token = useAuthStore.getState().token;
    if (!token || (getTokenExpiresAt(token) ?? 0) <= Date.now()) {
      throw new Error('Phiên đăng nhập đã hết hạn.');
    }
    const response = await fetch(`${API_BASE_URL}${path(id)}/ack`, {
      method: 'POST', headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` },
      body: JSON.stringify({ kind }), signal, cache: 'no-store',
    });
    if (!response.ok || response.headers.get('X-Audio-Format') !== 'pcm') {
      throw new Error('Không thể tải câu đệm phản hồi.');
    }
    return response;
  },
};
