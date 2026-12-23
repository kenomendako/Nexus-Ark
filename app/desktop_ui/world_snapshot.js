const isObject = value => value !== null && typeof value === 'object' && !Array.isArray(value);

function normalizeAreas(value) {
  if (!isObject(value)) return null;
  const areas = Object.create(null);
  for (const [area, places] of Object.entries(value)) {
    if (typeof area !== 'string' || !isObject(places)) return null;
    areas[area] = Object.create(null);
    for (const [place, content] of Object.entries(places)) {
      if (typeof place !== 'string' || typeof content !== 'string') return null;
      areas[area][place] = content;
    }
  }
  return areas;
}

export function snapshotFrom(value, room) {
  const candidate = isObject(value?.snapshot) ? value.snapshot : value;
  if (!isObject(candidate) || candidate.room_id !== room ||
      typeof candidate.version !== 'string' || !/^[a-f0-9]{64}$/.test(candidate.version) ||
      typeof candidate.raw !== 'string') return null;
  const areas = normalizeAreas(candidate.areas);
  if (!areas) return null;
  return {
    room_id: room,
    version: String(candidate.version),
    raw: candidate.raw,
    areas,
  };
}
