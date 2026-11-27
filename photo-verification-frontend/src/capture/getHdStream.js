// capture/getHdStream.js
export async function getHdStream() {
  const constraints = {
    video: {
      facingMode: "user",
      width:  { ideal: 2560, min: 1280 },   // mobile front cam often 1920-2560
      height: { ideal: 1920, min: 960 },
      aspectRatio: { ideal: 4 / 3 },
      frameRate: { ideal: 30, min: 15 },
      resizeMode: "none",                    // Safari: don't auto-downscale
    },
    audio: false,
  };

  const stream = await navigator.mediaDevices.getUserMedia(constraints);

  // ALWAYS read actual settings — mobile Safari commonly caps lower than requested
  const track = stream.getVideoTracks()[0];
  const settings = track.getSettings();
  return {
    stream,
    actualWidth:  settings.width  || 1280,
    actualHeight: settings.height || 960,
  };
}

