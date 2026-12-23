export function selectedFileSignature(file) {
  if (!file) {
    return null;
  }
  return {
    name: file.name || "",
    size: Number(file.size || 0),
    lastModified: Number(file.lastModified || 0)
  };
}

function attachmentExtension(name) {
  const value = String(name || "").toLowerCase();
  const dot = value.lastIndexOf(".");
  return dot >= 0 ? value.slice(dot) : "";
}

export function attachmentDescriptor(raw) {
  if (typeof raw !== "string" || !raw) return null;
  return { path: raw, name: raw.split(/[\\/]/).pop() || "添付ファイル" };
}

export function attachmentIsImage(descriptor) {
  return [".png", ".jpg", ".jpeg", ".webp", ".gif", ".apng", ".bmp", ".avif", ".tif", ".tiff", ".heic", ".heif"]
    .includes(attachmentExtension(descriptor?.name));
}

export function attachmentPreviewKind(name, mediaType) {
  const type = String(mediaType || "application/octet-stream").toLowerCase();
  if (type.startsWith("audio/")) return "audio";
  if (type.startsWith("video/")) return "video";
  if (type.startsWith("text/") || [
    ".md", ".markdown", ".txt", ".py", ".json", ".html", ".htm", ".css",
    ".js", ".ts", ".tsx", ".jsx", ".csv", ".xml", ".yaml", ".yml"
  ].includes(attachmentExtension(name))) return "text";
  return null;
}
