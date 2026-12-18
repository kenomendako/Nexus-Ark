export const TTS_MODE_STORAGE_KEY = 'nexusArk.desktop.ui.ttsMode';

const MAX_AUDIO_BYTES = 20 * 1024 * 1024;
const MIME_CANDIDATES = [
  'audio/webm;codecs=opus',
  'audio/webm',
  'audio/mp4',
  'audio/ogg;codecs=opus',
];

export function getTtsMode() {
  try {
    return localStorage.getItem(TTS_MODE_STORAGE_KEY) === 'split' ? 'split' : 'trim';
  } catch {
    return 'trim';
  }
}

export function setTtsMode(mode) {
  const normalized = mode === 'split' ? 'split' : 'trim';
  try {
    localStorage.setItem(TTS_MODE_STORAGE_KEY, normalized);
  } catch {
    // localStorage が利用できない環境では保存をスキップする
  }
  return normalized;
}

function filenameForMime(mimeType) {
  if (typeof mimeType === 'string') {
    if (mimeType.includes('mp4')) return 'voice.mp4';
    if (mimeType.includes('ogg')) return 'voice.ogg';
  }
  return 'voice.webm';
}

export class VoiceIOController {
  constructor({ api, room, epoch, onTranscript = () => {}, onStatus = () => {} }) {
    this.api = api;
    this.room = room;
    this.epoch = epoch;
    this.onTranscript = onTranscript;
    this.onStatus = onStatus;

    this.playSerial = 0;
    this.activeAudio = null;
    this.activeUrls = new Set();
    this.stopReject = null;

    this.recorder = null;
    this.mediaStream = null;
    this.recordingCancelled = false;
    this.transcribeSerial = 0;

    this.playbackControls = document.getElementById('playback-controls');
    this.playbackStatus = document.getElementById('playback-status');
    this.stopPreviewAudio = document.getElementById('stop-preview-audio');
    if (this.stopPreviewAudio) {
      this.stopPreviewAudio.addEventListener('click', () => this.stopPlayback());
    }

    this.voiceRecordingBar = document.getElementById('voice-recording-bar');
    this.voiceRecordingStatus = document.getElementById('voice-recording-status');
    this.voiceRecordingStop = document.getElementById('voice-recording-stop');
    this.voiceRecordingCancel = document.getElementById('voice-recording-cancel');
    if (this.voiceRecordingStop) {
      this.voiceRecordingStop.addEventListener('click', () => this.stopRecording(false));
    }
    if (this.voiceRecordingCancel) {
      this.voiceRecordingCancel.addEventListener('click', () => this.stopRecording(true));
    }
  }

  async speak({ text, mode = getTtsMode(), label = '' } = {}) {
    const trimmed = typeof text === 'string' ? text.trim() : '';
    if (!trimmed || !this.room()) return;

    this.stopPlayback();
    const serial = ++this.playSerial;
    const currentEpoch = this.epoch();
    const currentRoom = this.room();
    const isValid = () =>
      serial === this.playSerial &&
      currentEpoch === this.epoch() &&
      currentRoom === this.room();

    if (this.playbackControls) this.playbackControls.hidden = false;
    if (this.playbackStatus) {
      this.playbackStatus.textContent = label ? `${label}の音声を生成中…` : '読み上げ音声を生成中…';
    }

    try {
      const res = await this.api.synthesizeSpeech(currentRoom, { text: trimmed, mode });
      if (!isValid()) return;

      const ids = Array.isArray(res?.audio_ids) && res.audio_ids.length
        ? res.audio_ids
        : (res?.audio_id ? [res.audio_id] : []);
      if (!ids.length) throw new Error('no audio');

      for (let index = 0; index < ids.length; index += 1) {
        if (!isValid()) return;
        const blob = await this.api.fetchAudioBlob(ids[index]);
        if (!isValid()) return;
        await this._playBlob(blob, serial, index + 1, ids.length);
      }
    } catch (err) {
      if (isValid()) {
        this.onStatus(err?.apiMessage || '音声を生成・再生できませんでした。', true);
      }
    } finally {
      if (serial === this.playSerial) {
        if (this.playbackControls) this.playbackControls.hidden = true;
        if (this.playbackStatus) this.playbackStatus.textContent = '';
      }
    }
  }

  _playBlob(blob, serial, index, total) {
    if (serial !== this.playSerial) {
      return Promise.reject(new Error('playback stopped'));
    }

    const url = URL.createObjectURL(blob);
    this.activeUrls.add(url);
    const audio = new Audio(url);
    this.activeAudio = audio;

    if (this.playbackStatus) {
      this.playbackStatus.textContent = total > 1 ? `読み上げ中 (${index}/${total})…` : '読み上げ中…';
    }

    return new Promise((resolve, reject) => {
      let settled = false;

      const cleanup = () => {
        audio.removeEventListener('ended', onEnded);
        audio.removeEventListener('error', onError);
        if (this.stopReject === onStop) this.stopReject = null;
        if (this.activeAudio === audio) this.activeAudio = null;
        this.activeUrls.delete(url);
        try {
          URL.revokeObjectURL(url);
        } catch {
          // ignore
        }
      };

      const finish = (fn, value) => {
        if (settled) return;
        settled = true;
        cleanup();
        fn(value);
      };

      const onEnded = () => finish(resolve);
      const onError = () => finish(reject, new Error('音声の再生に失敗しました。'));
      const onStop = () => finish(reject, new Error('playback stopped'));

      this.stopReject = onStop;
      audio.addEventListener('ended', onEnded);
      audio.addEventListener('error', onError);

      try {
        const playResult = audio.play();
        if (playResult && typeof playResult.then === 'function') {
          playResult.catch((err) => {
            finish(reject, err instanceof Error ? err : new Error('音声の再生に失敗しました。'));
          });
        }
      } catch (err) {
        finish(reject, err instanceof Error ? err : new Error('音声の再生に失敗しました。'));
      }
    });
  }

  stopPlayback() {
    this.playSerial += 1;

    if (this.stopReject) {
      const rejectPending = this.stopReject;
      this.stopReject = null;
      rejectPending();
    }

    if (this.activeAudio) {
      try {
        this.activeAudio.pause();
        this.activeAudio.currentTime = 0;
      } catch {
        // ignore
      }
      this.activeAudio = null;
    }

    for (const url of this.activeUrls) {
      try {
        URL.revokeObjectURL(url);
      } catch {
        // ignore
      }
    }
    this.activeUrls.clear();

    if (this.playbackControls) this.playbackControls.hidden = true;
    if (this.playbackStatus) this.playbackStatus.textContent = '';
  }

  isRecording() {
    return Boolean(this.recorder && this.recorder.state !== 'inactive');
  }

  async toggleRecording() {
    if (this.isRecording()) {
      this.stopRecording(false);
      return;
    }
    await this._startRecording();
  }

  async _startRecording() {
    if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === 'undefined') {
      this.onStatus('マイクを利用できません。音声ファイルから文字起こしをお試しください。', true);
      return;
    }

    const startRoom = this.room();
    const startEpoch = this.epoch();
    if (!startRoom) return;

    let stream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    } catch {
      this.onStatus('マイクへのアクセスが許可されませんでした。音声ファイルから文字起こしをお試しください。', true);
      return;
    }

    if (startRoom !== this.room() || startEpoch !== this.epoch() || this.isRecording()) {
      stream.getTracks().forEach((track) => track.stop());
      return;
    }

    const mimeType = typeof MediaRecorder.isTypeSupported === 'function'
      ? MIME_CANDIDATES.find((candidate) => MediaRecorder.isTypeSupported(candidate)) || ''
      : '';

    let recorder;
    try {
      recorder = new MediaRecorder(stream, mimeType ? { mimeType } : undefined);
    } catch {
      stream.getTracks().forEach((track) => track.stop());
      this.onStatus('マイク録音を開始できませんでした。音声ファイルから文字起こしをお試しください。', true);
      return;
    }

    const chunks = [];
    this.recorder = recorder;
    this.mediaStream = stream;
    this.recordingCancelled = false;

    recorder.ondataavailable = (event) => {
      if (event.data && event.data.size > 0) {
        chunks.push(event.data);
      }
    };

    recorder.onerror = () => {
      stream.getTracks().forEach((track) => track.stop());
      if (this.recorder === recorder) this.recorder = null;
      if (this.mediaStream === stream) this.mediaStream = null;
      if (this.voiceRecordingBar) this.voiceRecordingBar.hidden = true;
      if (!this.recordingCancelled) {
        this.onStatus('録音中にエラーが発生しました。', true);
      }
    };

    recorder.onstop = async () => {
      stream.getTracks().forEach((track) => track.stop());
      if (this.recorder === recorder) this.recorder = null;
      if (this.mediaStream === stream) this.mediaStream = null;

      if (this.recordingCancelled) {
        if (this.voiceRecordingBar) this.voiceRecordingBar.hidden = true;
        if (this.voiceRecordingStatus) this.voiceRecordingStatus.textContent = '';
        return;
      }

      const resolvedType = recorder.mimeType || mimeType || 'audio/webm';
      const blob = new Blob(chunks, { type: resolvedType });
      await this._transcribeBlob(blob, filenameForMime(resolvedType));
    };

    if (this.voiceRecordingBar) this.voiceRecordingBar.hidden = false;
    if (this.voiceRecordingStatus) {
      this.voiceRecordingStatus.textContent = '録音中… 話し終えたら「録音終了して文字起こし」を押してください。';
    }
    if (this.voiceRecordingStop) this.voiceRecordingStop.disabled = false;

    try {
      recorder.start();
    } catch {
      stream.getTracks().forEach((track) => track.stop());
      if (this.recorder === recorder) this.recorder = null;
      if (this.mediaStream === stream) this.mediaStream = null;
      if (this.voiceRecordingBar) this.voiceRecordingBar.hidden = true;
      this.onStatus('マイク録音を開始できませんでした。', true);
    }
  }

  stopRecording(cancel = false) {
    this.recordingCancelled = Boolean(cancel);
    if (this.recordingCancelled && this.voiceRecordingBar) {
      this.voiceRecordingBar.hidden = true;
    }

    if (this.isRecording()) {
      try {
        this.recorder.stop();
      } catch {
        if (this.mediaStream) {
          this.mediaStream.getTracks().forEach((track) => track.stop());
          this.mediaStream = null;
        }
        this.recorder = null;
      }
    }
  }

  async transcribeFile(file) {
    if (!file) return;
    await this._transcribeBlob(file, file.name || 'voice.webm');
  }

  async _transcribeBlob(blob, filename) {
    if (blob.size > MAX_AUDIO_BYTES) {
      if (this.voiceRecordingBar) this.voiceRecordingBar.hidden = true;
      if (this.voiceRecordingStop) this.voiceRecordingStop.disabled = false;
      this.onStatus('音声ファイルは20 MiB以下にしてください。', true);
      return;
    }

    const room = this.room();
    const epoch = this.epoch();
    if (!room) {
      if (this.voiceRecordingBar) this.voiceRecordingBar.hidden = true;
      return;
    }

    const serial = ++this.transcribeSerial;

    if (this.voiceRecordingBar) this.voiceRecordingBar.hidden = false;
    if (this.voiceRecordingStop) this.voiceRecordingStop.disabled = true;
    if (this.voiceRecordingStatus) this.voiceRecordingStatus.textContent = '文字起こし中…';

    try {
      const res = await this.api.transcribeVoice(room, blob, filename);
      if (room !== this.room() || epoch !== this.epoch() || serial !== this.transcribeSerial) return;

      if (res?.uncertain) {
        this.onStatus('音声を聞き取れませんでした。もう一度お試しください。', true);
      } else if (typeof res?.text === 'string' && res.text.trim()) {
        this.onTranscript(res.text.trim());
        this.onStatus('音声を入力欄へ文字起こししました。', false);
      } else {
        this.onStatus('文字起こし結果が空でした。', true);
      }
    } catch (err) {
      if (room === this.room() && epoch === this.epoch() && serial === this.transcribeSerial) {
        this.onStatus(err?.apiMessage || '音声の文字起こしに失敗しました。', true);
      }
    } finally {
      if (serial === this.transcribeSerial) {
        if (this.voiceRecordingBar) this.voiceRecordingBar.hidden = true;
        if (this.voiceRecordingStop) this.voiceRecordingStop.disabled = false;
        if (this.voiceRecordingStatus) this.voiceRecordingStatus.textContent = '';
      }
    }
  }

  roomChanged() {
    this.transcribeSerial += 1;
    this.stopPlayback();
    this.stopRecording(true);
  }

  reset() {
    this.roomChanged();
  }
}
