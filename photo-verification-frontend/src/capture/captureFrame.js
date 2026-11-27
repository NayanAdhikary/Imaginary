// capture/captureFrame.js

/**
 * Captures high-definition, strictly VERTICAL (3:4 portrait) photo from video stream.
 * 
 * Auto-crops horizontal camera/sensor feeds (16:9, 4:3 landscape) to centered 3:4 vertical
 * portrait framing matching the on-screen face oval guide, scaled to Ultra-HD (2400x3200).
 */
export async function captureFrame(video, quality = 0.98) {
  const TARGET_ASPECT = 3 / 4; // Width / Height = 0.75 (Vertical Portrait)
  const OUTPUT_WIDTH = 2400;
  const OUTPUT_HEIGHT = 3200;

  // 1. Hardware ImageCapture API (Chrome on Android, supported webcams)
  const stream = video?.srcObject;
  if (stream && typeof window !== 'undefined' && 'ImageCapture' in window) {
    try {
      const track = stream.getVideoTracks()[0];
      if (track && track.readyState === 'live') {
        const imageCapture = new window.ImageCapture(track);

        const photoSettings = {};
        try {
          if (typeof imageCapture.getPhotoCapabilities === 'function') {
            const caps = await imageCapture.getPhotoCapabilities();
            if (caps?.imageWidth?.max && caps?.imageHeight?.max) {
              photoSettings.imageWidth = caps.imageWidth.max;
              photoSettings.imageHeight = caps.imageHeight.max;
            }
          }
        } catch (capErr) {
          // Proceed with default photo settings
        }

        const rawBlob = await imageCapture.takePhoto(photoSettings);
        if (rawBlob && rawBlob.size > 0) {
          try {
            const bmp = await createImageBitmap(rawBlob);
            const srcW = bmp.width;
            const srcH = bmp.height;

            // Compute centered 3:4 vertical crop
            let cropW, cropH, cropX, cropY;
            if (srcW / srcH > TARGET_ASPECT) {
              // Wider than 3:4 (e.g. landscape 4:3 or 16:9) -> crop horizontal margins
              cropH = srcH;
              cropW = Math.round(srcH * TARGET_ASPECT);
              cropX = Math.round((srcW - cropW) / 2);
              cropY = 0;
            } else {
              // Taller than 3:4 -> crop vertical margins
              cropW = srcW;
              cropH = Math.round(srcW / TARGET_ASPECT);
              cropX = 0;
              cropY = Math.round((srcH - cropH) / 2);
            }

            const canvas = document.createElement("canvas");
            canvas.width = OUTPUT_WIDTH;
            canvas.height = OUTPUT_HEIGHT;

            const ctx = canvas.getContext("2d", { alpha: false });
            ctx.imageSmoothingEnabled = true;
            ctx.imageSmoothingQuality = "high";
            try {
              ctx.filter = "contrast(1.04) brightness(1.02) saturate(1.02)";
            } catch (e) {}

            ctx.drawImage(bmp, cropX, cropY, cropW, cropH, 0, 0, OUTPUT_WIDTH, OUTPUT_HEIGHT);
            bmp.close();

            const verticalBlob = await new Promise((resolve, reject) => {
              canvas.toBlob(
                b => (b ? resolve(b) : reject(new Error("Canvas toBlob failed"))),
                "image/jpeg",
                Math.max(quality, 0.98)
              );
            });

            return {
              blob: verticalBlob,
              width: OUTPUT_WIDTH,
              height: OUTPUT_HEIGHT,
              capturedAt: new Date()
            };
          } catch (bmpErr) {
            console.warn("ImageBitmap vertical crop fallback:", bmpErr);
          }
        }
      }
    } catch (icError) {
      console.warn("ImageCapture takePhoto fallback to video frame:", icError);
    }
  }

  // 2. High-precision Video Element Frame Grab with Centered 3:4 Vertical Crop
  const w = video.videoWidth;
  const h = video.videoHeight;

  if (!w || !h) {
    return Promise.reject(new Error("Video dimensions not ready"));
  }

  // Compute centered 3:4 vertical crop coordinates from native video stream
  let cropW, cropH, cropX, cropY;
  if (w / h > TARGET_ASPECT) {
    // Landscape stream (e.g. 1920x1080 or 1280x720) -> crop sides to vertical 3:4
    cropH = h;
    cropW = Math.round(h * TARGET_ASPECT);
    cropX = Math.round((w - cropW) / 2);
    cropY = 0;
  } else {
    // Portrait stream
    cropW = w;
    cropH = Math.round(w / TARGET_ASPECT);
    cropX = 0;
    cropY = Math.round((h - cropH) / 2);
  }

  const canvas = document.createElement("canvas");
  canvas.width = OUTPUT_WIDTH;
  canvas.height = OUTPUT_HEIGHT;

  const ctx = canvas.getContext("2d", {
    alpha: false,
    desynchronized: false,
    willReadFrequently: false,
  });

  ctx.imageSmoothingEnabled = true;
  ctx.imageSmoothingQuality = "high";
  try {
    ctx.filter = "contrast(1.04) brightness(1.02) saturate(1.02)";
  } catch (e) {}

  // Draw centered vertical crop scaled to Ultra-HD (2400x3200)
  ctx.drawImage(video, cropX, cropY, cropW, cropH, 0, 0, OUTPUT_WIDTH, OUTPUT_HEIGHT);

  return new Promise((resolve, reject) => {
    canvas.toBlob(
      blob => {
        if (!blob) return reject(new Error("toBlob failed"));
        resolve({
          blob,
          width: OUTPUT_WIDTH,
          height: OUTPUT_HEIGHT,
          capturedAt: new Date()
        });
      },
      "image/jpeg",
      Math.max(quality, 0.98)
    );
  });
}
