import React, { useEffect, useRef, useState } from 'react';
import mpegts from 'mpegts.js';
import Hls from 'hls.js';
import { Copy, RefreshCw, Volume2, VolumeX, X, AlertTriangle, Tv } from 'lucide-react';
import { copyToClipboard, getToken } from '../api/client.js';

export default function StreamPlayerModal({ stream, onClose, onNotify }) {
  const videoRef = useRef(null);
  const playerRef = useRef(null);
  const [muted, setMuted] = useState(false);
  const [error, setError] = useState('');
  const [stats, setStats] = useState({ speedKbps: 0, resolution: '' });
  const [reloadTick, setReloadTick] = useState(0);

  useEffect(() => {
    if (!stream || !videoRef.current) return undefined;

    setError('');
    const videoEl = videoRef.current;
    const token = encodeURIComponent(getToken());
    // mpegts.js Web Worker runs in a blob: context and requires an absolute URL
    const proxyUrl = stream.proxy_url
      ? new URL(`${stream.proxy_url}?token=${token}`, window.location.origin).href
      : stream.http_url;

    let mpegtsPlayer = null;
    let hlsPlayer = null;

    const cleanup = () => {
      if (mpegtsPlayer) {
        try {
          mpegtsPlayer.pause();
          mpegtsPlayer.unload();
          mpegtsPlayer.detachMediaElement();
          mpegtsPlayer.destroy();
        } catch {
          // ignore teardown errors
        }
        mpegtsPlayer = null;
      }
      if (hlsPlayer) {
        try {
          hlsPlayer.destroy();
        } catch {
          // ignore
        }
        hlsPlayer = null;
      }
      playerRef.current = null;
    };

    if (!proxyUrl) {
      setError('Este canal no tiene una salida HTTP Unicast configurada.');
      return cleanup;
    }

    if (proxyUrl.includes('.m3u8')) {
      if (Hls.isSupported()) {
        hlsPlayer = new Hls({ liveSyncDurationCount: 2 });
        hlsPlayer.loadSource(proxyUrl);
        hlsPlayer.attachMedia(videoEl);
        hlsPlayer.on(Hls.Events.MANIFEST_PARSED, () => {
          videoEl.play().catch(() => {});
        });
        hlsPlayer.on(Hls.Events.ERROR, (_e, data) => {
          if (data.fatal) {
            setError(`Error HLS: ${data.details || 'Stream no disponible'}`);
          }
        });
        playerRef.current = hlsPlayer;
      } else if (videoEl.canPlayType('application/vnd.apple.mpegurl')) {
        videoEl.src = proxyUrl;
        videoEl.play().catch(() => {});
      }
    } else if (mpegts.isSupported()) {
      mpegtsPlayer = mpegts.createPlayer(
        {
          type: 'mpegts',
          isLive: true,
          url: proxyUrl,
        },
        {
          enableWorker: true,
          liveBufferLatencyChasing: true,
          liveBufferLatencyMaxLatency: 3.5,
          liveBufferLatencyMinRemain: 0.8,
        }
      );
      mpegtsPlayer.attachMediaElement(videoEl);
      mpegtsPlayer.load();
      mpegtsPlayer.play().catch(() => {
        setMuted(true);
        videoEl.muted = true;
        videoEl.play().catch(() => {});
      });

      mpegtsPlayer.on(mpegts.Events.STATISTICS_INFO, (info) => {
        setStats((prev) => ({
          ...prev,
          speedKbps: info.speed ? Math.round(info.speed * 8) : prev.speedKbps,
        }));
      });

      mpegtsPlayer.on(mpegts.Events.ERROR, (errType, errDetail) => {
        setError(`Error MPEG-TS (${errType}): ${errDetail}. Verifique que el canal no esté cifrado y que el codec sea H.264/AAC.`);
      });
      playerRef.current = mpegtsPlayer;
    } else {
      setError('Su navegador no soporta Media Source Extensions (mpegts.js). Use VLC con la URL HTTP.');
    }

    const onLoadedMeta = () => {
      if (videoEl.videoWidth && videoEl.videoHeight) {
        setStats((prev) => ({
          ...prev,
          resolution: `${videoEl.videoWidth}x${videoEl.videoHeight}`,
        }));
      }
    };
    videoEl.addEventListener('loadedmetadata', onLoadedMeta);

    return () => {
      videoEl.removeEventListener('loadedmetadata', onLoadedMeta);
      cleanup();
    };
  }, [stream, reloadTick]);

  if (!stream) return null;

  const copyText = async (text, label) => {
    if (!text) return;
    const ok = await copyToClipboard(text);
    onNotify?.(
      ok ? `${label} copiada al portapapeles` : `No se pudo copiar ${label}`,
      ok ? 'success' : 'error'
    );
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/80 p-4 backdrop-blur-sm">
      <div className="w-full max-w-4xl overflow-hidden rounded-xl border border-[#24324a] bg-[#111827] shadow-2xl">
        {/* Header */}
        <div className="flex items-center justify-between border-b border-[#1f2a3d] bg-[#0e1420] px-4 py-3">
          <div className="flex items-center gap-2.5">
            <Tv className="h-4 w-4 text-blue-400" />
            <div>
              <h3 className="text-sm font-bold text-white">
                {stream.name}
                <span className="ml-2 font-mono text-xs font-normal text-slate-400">
                  SID {stream.sid} • adapter{stream.adapter_num} ({stream.delivery_system})
                </span>
              </h3>
            </div>
          </div>
          <button
            onClick={onClose}
            className="rounded p-1 text-slate-400 transition hover:bg-slate-800 hover:text-white"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* Video canvas */}
        <div className="relative aspect-video w-full bg-black">
          <video
            ref={videoRef}
            className="h-full w-full object-contain"
            controls
            autoPlay
            muted={muted}
            playsInline
          />
          {error && (
            <div className="absolute inset-x-4 bottom-4 flex items-center gap-2 rounded-lg border border-rose-500/40 bg-rose-950/90 px-3 py-2 text-xs text-rose-200">
              <AlertTriangle className="h-4 w-4 shrink-0 text-rose-400" />
              <span>{error}</span>
            </div>
          )}
        </div>

        {/* Footer controls & URLs */}
        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-[#1f2a3d] bg-[#0e1420] px-4 py-3 text-xs">
          <div className="flex items-center gap-4 font-mono text-[11px] text-slate-400">
            <span>
              Res: <strong className="text-slate-200">{stats.resolution || 'Detectando...'}</strong>
            </span>
            <span>
              Bitrate:{' '}
              <strong className="text-emerald-300">
                {stats.speedKbps || Math.round(stream.bitrate_kbps || 0)} kbps
              </strong>
            </span>
            <span>
              C/N:{' '}
              <strong className="text-sky-300">
                {stream.signal?.cnr_db != null ? `${stream.signal.cnr_db} dB` : '--'}
              </strong>
            </span>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <button
              onClick={() => {
                setMuted((m) => {
                  const next = !m;
                  if (videoRef.current) videoRef.current.muted = next;
                  return next;
                });
              }}
              className="noc-btn-secondary"
            >
              {muted ? <VolumeX className="h-3.5 w-3.5" /> : <Volume2 className="h-3.5 w-3.5" />}
              {muted ? 'Silenciado' : 'Audio'}
            </button>
            <button onClick={() => setReloadTick((n) => n + 1)} className="noc-btn-secondary">
              <RefreshCw className="h-3.5 w-3.5" />
              Recargar
            </button>
            {stream.http_url && (
              <button
                onClick={() => copyText(stream.http_url, 'URL HTTP')}
                className="noc-btn-primary"
              >
                <Copy className="h-3.5 w-3.5" />
                Copiar HTTP
              </button>
            )}
            {stream.udp_url && (
              <button
                onClick={() => copyText(stream.udp_url, 'URL UDP')}
                className="noc-btn-secondary"
              >
                <Copy className="h-3.5 w-3.5" />
                Copiar UDP
              </button>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
