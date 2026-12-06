'use client';

import { useCallback, useEffect, useRef, useState } from 'react';

const CAMERA_CONSTRAINTS: MediaStreamConstraints = {
  audio: false,
  video: {
    facingMode: 'user',
    width: { ideal: 640 },
    height: { ideal: 360 },
  },
};

const ERROR_MESSAGES = {
  unsupported: 'Trình duyệt hoặc kết nối chưa hỗ trợ camera.',
  denied: 'Bạn đã từ chối quyền truy cập camera.',
  notFound: 'Không tìm thấy camera trên thiết bị.',
  inUse: 'Camera đang được sử dụng bởi ứng dụng khác.',
  disconnected: 'Camera đã ngắt kết nối.',
  generic: 'Không thể bật camera lúc này.',
} as const;

function mapCameraError(cause: unknown): string {
  if (cause instanceof DOMException) {
    if (cause.name === 'NotAllowedError' || cause.name === 'SecurityError') return ERROR_MESSAGES.denied;
    if (cause.name === 'NotFoundError' || cause.name === 'OverconstrainedError') return ERROR_MESSAGES.notFound;
    if (cause.name === 'NotReadableError' || cause.name === 'AbortError') return ERROR_MESSAGES.inUse;
  }
  return cause instanceof Error && cause.message ? cause.message : ERROR_MESSAGES.generic;
}

async function hasVideoInputDevice(): Promise<boolean> {
  if (typeof navigator === 'undefined' || !navigator.mediaDevices?.enumerateDevices) return true;
  try {
    const devices = await navigator.mediaDevices.enumerateDevices();
    return devices.some(device => device.kind === 'videoinput');
  } catch {
    return true;
  }
}

function stopTracks(stream: MediaStream | null) {
  if (!stream) return;
  for (const track of stream.getTracks()) {
    track.onended = null;
    track.stop();
  }
}

export function useCandidateCamera() {
  const [active, setActive] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const streamRef = useRef<MediaStream | null>(null);
  const videoElRef = useRef<HTMLVideoElement | null>(null);
  const requestIdRef = useRef(0);
  const unmountedRef = useRef(false);

  const attachStream = useCallback((element: HTMLVideoElement | null, stream: MediaStream | null) => {
    if (!element) return;
    if (element.srcObject !== stream) element.srcObject = stream;
    if (stream) {
      element.muted = true;
      element.playsInline = true;
      void element.play().catch(() => {});
    }
  }, []);

  const videoRef = useCallback((element: HTMLVideoElement | null) => {
    videoElRef.current = element;
    attachStream(element, streamRef.current);
  }, [attachStream]);

  const stop = useCallback(() => {
    requestIdRef.current++;
    stopTracks(streamRef.current);
    streamRef.current = null;
    if (videoElRef.current) videoElRef.current.srcObject = null;
    setActive(false);
    setLoading(false);
  }, []);

  const start = useCallback(async (silentWhenUnavailable = false) => {
    if (streamRef.current && streamRef.current.getVideoTracks().some(t => t.readyState === 'live')) {
      setActive(true);
      return;
    }
    if (typeof window === 'undefined' || !window.isSecureContext || !navigator.mediaDevices?.getUserMedia) {
      if (!silentWhenUnavailable) setError(ERROR_MESSAGES.unsupported);
      return;
    }
    if (silentWhenUnavailable && !(await hasVideoInputDevice())) {
      setError(ERROR_MESSAGES.notFound);
      return;
    }

    const requestId = ++requestIdRef.current;
    setLoading(true);
    setError('');
    try {
      const stream = await navigator.mediaDevices.getUserMedia(CAMERA_CONSTRAINTS);
      const videoTracks = stream.getVideoTracks();
      if (unmountedRef.current || requestId !== requestIdRef.current) {
        stopTracks(stream);
        return;
      }
      if (!videoTracks.length || videoTracks.every(track => track.readyState === 'ended')) {
        stopTracks(stream);
        setError(ERROR_MESSAGES.notFound);
        return;
      }
      stopTracks(streamRef.current);
      streamRef.current = stream;
      videoTracks[0].onended = () => {
        if (streamRef.current !== stream) return;
        streamRef.current = null;
        if (videoElRef.current) videoElRef.current.srcObject = null;
        if (!unmountedRef.current) {
          setActive(false);
          setError(ERROR_MESSAGES.disconnected);
        }
      };
      attachStream(videoElRef.current, stream);
      setActive(true);
    } catch (cause) {
      if (!unmountedRef.current && requestId === requestIdRef.current) {
        setActive(false);
        setError(mapCameraError(cause));
      }
    } finally {
      if (!unmountedRef.current && requestId === requestIdRef.current) {
        setLoading(false);
      }
    }
  }, [attachStream]);

  const autoStart = useCallback(() => start(true), [start]);

  const toggle = useCallback(() => {
    if (active || loading) {
      stop();
      setError('');
      return;
    }
    void start(false);
  }, [active, loading, start, stop]);

  useEffect(() => {
    unmountedRef.current = false;
    return () => {
      unmountedRef.current = true;
      stopTracks(streamRef.current);
      streamRef.current = null;
    };
  }, []);

  return { active, loading, error, videoRef, start, autoStart, stop, toggle };
}

export type CandidateCameraController = ReturnType<typeof useCandidateCamera>;
