export function validateTemporary(room, data) {
  if (data.room_id !== room || typeof data.active !== 'boolean' || !/^[a-f0-9]{64}$/.test(data.revision)) {
    throw new Error('temporary location mismatch');
  }
}

export function temporaryFields(data) {
  return {
    name: data?.location_name || '',
    scenery: data?.scenery_text || '',
  };
}
