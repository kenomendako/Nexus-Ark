const CHAT_TURN_BYTES=50*1024*1024;
export const chatTotalError='添付は1回の送信につき合計50 MiBまでです。';
export function exceedsChatTotal(s, addedSize) {
  // 旧下書きで容量が不明なファイルも、送信前のAPI照合で検査する。
  return s.draftAttachments.reduce((sum, item) => sum + (item.size ?? 0), addedSize) > CHAT_TURN_BYTES;
}

export function chatFileKind(path) {
  const extension=path.split('.').at(-1)?.toLowerCase();
  if(['png','jpg','jpeg','webp','gif','apng','bmp','avif','tiff','tif','heic','heif'].includes(extension))return '画像';
  if(['mp3','wav','ogg','oga','m4a','aac','flac','opus'].includes(extension))return '音声';
  if(extension==='webm')return '音声・動画';
  if(['mp4','mov','mkv','mpeg','mpg','avi','3gp'].includes(extension))return '動画';
  if(extension==='pdf')return 'PDF';
  if(['md','markdown'].includes(extension))return 'Markdown';
  if(['py','js','ts','json','html','htm','css','c','cpp','h','java','rs'].includes(extension))return 'コード';
  return 'テキスト';
}
