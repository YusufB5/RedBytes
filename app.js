/**
 * ASCILINE ENGINE - Pure & Performant Logic
 * =========================================
 * No decorative animations. Pure WebSocket streaming
 * and high-performance canvas rendering.
 * Includes an "Invisible Selection Layer" for text selection.
 */

const player    = document.getElementById('ascii-player');
const canvas    = document.getElementById('ascii-canvas');
const ctx       = canvas.getContext('2d');
const statusEl  = document.getElementById('status');
const container = document.getElementById('player-container');
const overlay   = document.getElementById('play-overlay');
const audioEl   = document.getElementById('ascii-audio');
const volumeSlider = document.getElementById('volume-slider');

const playPauseBtn = document.getElementById('play-pause-btn');
const seekBar = document.getElementById('seek-slider');
const timeCurrent = document.getElementById('time-current');
const timeTotal = document.getElementById('time-total');

// Added controls: skip buttons, played fill, and the hover scrub preview
const btnBack = document.getElementById('btn-back');
const btnFwd = document.getElementById('btn-fwd');
const seekPlayed = document.getElementById('seek-played');
const seekWrap = document.querySelector('.seek-wrap');
const seekPreview = document.getElementById('seek-preview');
const seekPreviewImg = document.getElementById('seek-preview-img');
const seekPreviewTime = document.getElementById('seek-preview-time');
let scrubMeta = null; // hover sprite layout from /scrub

function formatTime(seconds) {
    if (isNaN(seconds) || seconds < 0) return "00:00";
    const m = Math.floor(seconds / 60).toString().padStart(2, '0');
    const s = Math.floor(seconds % 60).toString().padStart(2, '0');
    return `${m}:${s}`;
}

// ── STATE ──
let state = 'IDLE'; // IDLE | PLAYING | PAUSED
let ws = null;
const frameBuffer = [];
const BUFFER_SIZE = 4;
let codecDecoder = null; // Adaptive codec decoder (codec.js)
let targetFps = 24;
let frameInterval = 1000 / targetFps;
let renderMode = 1;
let pixelMode = false;
let gpMode = false;
let ccMode = false;
let zwMode = false;
let readyToRender = false;

// Steganography Exfiltration State
let stegoByteBuffer  = [];     // Accumulated decoded bytes (payload only, post-header)
let stegoHeaderBytes = [];     // Bytes accumulated before header is parsed
let stegoPartialBits = [];     // Leftover bits that don't form a full byte yet
let stegoDownloadTriggered = false;
let expectedPayloadSize = 0;
let expectedFileName = "";
let headerParsed = false;
const STEGO_LUT = " `.-':_,^=;><+!rc*/z?sLTv)J7(|Fi{C}fI31tlu[neoZ5Yxjya]2ESwqkP6h9d4VpOGbUAKXHm8RD#$Bg0MNWQ%&@";
const STEGO_LUT_MAP = new Uint8Array(128); // charCode -> LUT index
(function buildLutMap() {
    STEGO_LUT_MAP.fill(0);
    for (let i = 0; i < STEGO_LUT.length; i++) {
        STEGO_LUT_MAP[STEGO_LUT.charCodeAt(i)] = i;
    }
})();
let pauseStartTime = 0;
let duration = 0;
let isSeeking = false;
let currentQueueIdx = 0;
let audioOffset = 0;

// Grid & Dimensions
let gridCols = 0, gridRows = 0;
let charWidth = 0, charHeight = 0;
let xPos = null, yPos = null;
let PARTICLE_CHUNK_SIZE = 4; // 1 = individual letters, 4 = 4x4 packets, 16 = 16x16 blocks
let chunkPx = null, chunkPy = null;
let numChunksX = 0, numChunksY = 0;

// Pixel Mode (--pixel) — ImageData pixel buffer
let dotImageData = null;

// Selection Layer optimization
const textDecoder = new TextDecoder();
let selectionBuffer = null;

// Timing & Metrics
let lastRenderTime = 0;
let frameCount = 0, currentFps = 0, lastFpsUpdate = 0;
let streamStartTime = 0;
let lastUiUpdateTime = 0;
let lastFormattedTime = "";

const CHAR_LUT = new Array(128);
for (let i = 0; i < 128; i++) CHAR_LUT[i] = String.fromCharCode(i);

// ═══════════════════════════════════════
//  CANVAS SETUP
// ═══════════════════════════════════════

function buildCanvas(cols, rows) {
    gridCols = cols;
    gridRows = rows;

    // Sizing and positioning for both layers
    const syncSize = (el) => {
        el.style.width  = container.clientWidth + 'px';
        el.style.height = container.clientHeight + 'px';
        el.style.objectFit = 'contain';
        el.style.position = 'absolute';
        el.style.top = '0';
        el.style.left = '0';
    };

    if (pixelMode) {
        // ── DOT MODE: 1 canvas pixel = 1 grid cell ──
        canvas.width  = cols;
        canvas.height = rows;
        canvas.style.display = 'block';
        canvas.style.imageRendering = 'pixelated';
        dotImageData = ctx.createImageData(cols, rows);
        // Pre-fill alpha channel to 255 (fully opaque)
        const d = dotImageData.data;
        for (let i = 3; i < d.length; i += 4) d[i] = 255;
        syncSize(canvas);
        // Hide selection layer — no text to select in dot mode
        player.style.display = 'none';
    } else {
        // ── STANDARD ASCII MODES (1-5) ──
        canvas.style.imageRendering = '';
        dotImageData = null;
        ctx.font = 'bold 8px Courier New';
        charWidth = ctx.measureText('M').width;
        charHeight = 8;
        
        const baseW = cols * charWidth;
        const baseH = rows * charHeight;
        
        // Canvas is 5x larger to allow particles to fly in from outside the container
        canvas.width  = baseW * 5;
        canvas.height = baseH * 5;
        canvas.style.display = 'block';

        // Selection Layer Buffer
        selectionBuffer = new Uint8Array((cols + 1) * rows);
        for (let r = 0; r < rows; r++) selectionBuffer[r * (cols + 1) + cols] = 10;

        const containerW = container.clientWidth;
        const containerH = container.clientHeight;
        const fitScaleX = containerW / baseW;
        const fitScaleY = containerH / baseH;
        const fitScale  = Math.min(fitScaleX, fitScaleY);
        
        const renderedW = baseW * fitScale;
        const renderedH = baseH * fitScale;
        const offsetX   = (containerW - renderedW) / 2;
        const offsetY   = (containerH - renderedH) / 2;

        player.style.width  = baseW + 'px';
        player.style.height = baseH + 'px';
        player.style.position = 'absolute';
        player.style.top = '0';
        player.style.left = '0';
        player.style.transformOrigin = 'top left';
        player.style.transform = `translate(${offsetX}px, ${offsetY}px) scale(${fitScale})`;
        player.style.fontSize = '8px';
        player.style.lineHeight = '8px';
        
        canvas.style.width = (canvas.width * fitScale) + 'px';
        canvas.style.height = (canvas.height * fitScale) + 'px';
        canvas.style.position = 'absolute';
        canvas.style.left = (offsetX - (baseW * 2 * fitScale)) + 'px';
        canvas.style.top = (offsetY - (baseH * 2 * fitScale)) + 'px';
        canvas.style.pointerEvents = 'none'; // Fixes the UI interaction bug

        ctx.font = 'bold 8px Courier New';
        ctx.textBaseline = 'top';
        xPos = new Float32Array(cols);
        yPos = new Float32Array(rows);
        
        const centerOffsetX = baseW * 2;
        const centerOffsetY = baseH * 2;
        
        for (let c = 0; c < cols; c++) xPos[c] = centerOffsetX + c * charWidth;
        for (let r = 0; r < rows; r++) yPos[r] = centerOffsetY + r * charHeight;
    }
    
    numChunksX = Math.ceil(cols / PARTICLE_CHUNK_SIZE);
    numChunksY = Math.ceil(rows / PARTICLE_CHUNK_SIZE);
    chunkPx = new Float32Array(numChunksX * numChunksY);
    chunkPy = new Float32Array(numChunksX * numChunksY);
    
    // Initialize chunks scattered far away
    for (let i = 0; i < numChunksX * numChunksY; i++) {
        // These act as offsets from their final target (0,0)
        chunkPx[i] = (Math.random() - 0.5) * canvas.width * 2;
        chunkPy[i] = (Math.random() - 0.5) * canvas.height * 2;
    }
}

// ═══════════════════════════════════════
//  STREAM CONTROL
// ═══════════════════════════════════════

function startStream() {
    if (state !== 'IDLE') return;
    overlay.classList.add('hidden');
    statusEl.textContent = 'Connecting...';
    statusEl.style.color = 'var(--accent-color)';
    connectWebSocket();
}

function connectWebSocket() {
    frameBuffer.length = 0;
    frameCount = 0;
    currentFps = 0;

    // Audio is loaded later in INIT handler (Audio Ready Gate).
    // Don't preload here — causes race conditions with vol=0 (204 response).

    const protocol = location.protocol === 'https:' ? 'wss:' : 'ws:';
    ws = new WebSocket(`${protocol}//${location.host}/ws?codec=adaptive`);
    ws.binaryType = 'arraybuffer';

    ws.onmessage = (event) => {
        if (typeof event.data === 'string') {
            if (event.data.startsWith('Error:')) {
                statusEl.textContent = event.data;
                statusEl.style.color = '#ff0000';
                if (ws) ws.close();
                setTimeout(() => finishStream(), 3000);
                return;
            }
            if (event.data.startsWith('INIT:')) {
                const p = event.data.split(':');
                targetFps = parseFloat(p[1]);
                frameInterval = 1000 / targetFps;
                renderMode = parseInt(p[2]);
                pixelMode = (p.length > 5 && parseInt(p[5]) === 1);
                const currentQueueIndex = (p.length > 6) ? parseInt(p[6]) : null;
                duration = (p.length > 7) ? parseFloat(p[7]) : 0;
                PARTICLE_CHUNK_SIZE = (p.length > 8) ? parseInt(p[8]) : 4;
                gpMode = (p.length > 9 && parseInt(p[9]) === 1);
                ccMode = (p.length > 10 && parseInt(p[10]) === 1);
                zwMode = (p.length > 11 && parseInt(p[11]) === 1);
                currentQueueIdx = currentQueueIndex !== null ? currentQueueIndex : 0;
                
                if (seekBar) {
                    seekBar.max = duration;
                    seekBar.value = 0;
                }
                if (timeTotal) timeTotal.textContent = formatTime(duration);
                if (timeCurrent) timeCurrent.textContent = "00:00";
                if (seekPlayed) seekPlayed.style.transform = 'scaleX(0)';

                audioOffset = 0;
                // Lazy-load hover thumbnails: only fetch on first hover
                const qIdx = currentQueueIdx;
                if (seekWrap && !scrubMeta) {
                    seekWrap.addEventListener('mouseenter', () => {
                        if (!scrubMeta) setupScrub(qIdx);
                    }, { once: true });
                }
                
                buildCanvas(parseInt(p[3]), parseInt(p[4]));

                // Initialize adaptive codec decoder (pixel=3 bytes, ASCII color=4 bytes)
                // Pixel mode explicitly bypasses the codec for maximum raw throughput
                if (typeof AscilineCodec !== 'undefined' && renderMode > 1 && !pixelMode) {
                    codecDecoder = AscilineCodec.makeDecoder(4);
                } else {
                    codecDecoder = null;
                }

                // ── AUDIO READY GATE ──
                // Buffer video frames but don't render until audio is ready.
                // This prevents the 0.5s initial stutter.
                readyToRender = false;
                state = 'PLAYING';

                const beginRendering = () => {
                    readyToRender = true;
                    streamStartTime = performance.now();
                    lastRenderTime = performance.now();
                    lastFpsUpdate = lastRenderTime;
                    requestAnimationFrame(renderFrame);
                };

                if (audioEl) {
                    audioEl.pause();
                    const qs = currentQueueIndex !== null ? `?v=${currentQueueIndex}&` : '?';
                    audioEl.src = `/audio${qs}t=${Date.now()}`;
                    audioEl.volume = volumeSlider ? volumeSlider.value : 1.0;
                    audioEl.load();
                    audioEl.play().catch(() => {});

                    // Wait for audio to actually start playing
                    if (audioEl.readyState >= 3) {
                        beginRendering();
                    } else {
                        audioEl.addEventListener('playing', beginRendering, { once: true });
                        // Fallback: if audio fails to load (vol=0 / 204), start after 500ms
                        setTimeout(() => {
                            if (!readyToRender) beginRendering();
                        }, 500);
                    }
                } else {
                    // No audio element at all → start immediately
                    beginRendering();
                }
                return;
            }
            
            // Mode 1: Text Frame with Timestamp
            const text = event.data;
            const newlineIdx = text.indexOf('\n');
            const frameIndex = parseInt(text.substring(0, newlineIdx));
            const frameTime = frameIndex / targetFps;
            const frameData = text.substring(newlineIdx + 1);
            frameBuffer.push({ data: frameData, time: frameTime });
        } else {
            // Binary Frames — decoded via adaptive codec (raw/zlib/delta)
            if (codecDecoder) {
                codecDecoder.decode(event.data).then(({ frameIndex, frame }) => {
                    const frameTime = frameIndex / targetFps;
                    frameBuffer.push({ data: frame, time: frameTime });
                });
            } else {
                // Fallback: legacy 4-byte header
                const buffer = event.data;
                const view = new DataView(buffer);
                const frameIndex = view.getUint32(0, false);
                const frameTime = frameIndex / targetFps;
                const frameData = new Uint8Array(buffer, 4);
                frameBuffer.push({ data: frameData, time: frameTime });
            }
        }

        while (frameBuffer.length > BUFFER_SIZE * 5) frameBuffer.shift();
    };

    ws.onopen = () => { statusEl.textContent = 'Buffering...'; };

    ws.onclose = () => {
        if (state === 'PLAYING' || state === 'PAUSED') {
            statusEl.textContent = 'Stream Ended.';
            statusEl.style.color = '#888';
            if (audioEl) audioEl.pause();
            setTimeout(() => finishStream(), 800);
        }
    };

    ws.onerror = () => {
        statusEl.textContent = 'Connection Error!';
        statusEl.style.color = '#ff0000';
        setTimeout(() => finishStream(), 2000);
    };
}

// ═══════════════════════════════════════
//  RENDER LOOP
// ═══════════════════════════════════════

function renderFrame(now) {
    if (state !== 'PLAYING' || !readyToRender) return;
    requestAnimationFrame(renderFrame);

    let masterClock;
    if (audioEl && audioEl.readyState >= 1 && !audioEl.paused) {
        masterClock = audioEl.currentTime + audioOffset;
    } else {
        masterClock = (now - streamStartTime) / 1000.0;
    }

    if (!isSeeking && seekBar) {
        if (now - lastUiUpdateTime >= 100) {
            seekBar.value = masterClock;
            if (seekPlayed && duration) seekPlayed.style.transform = `scaleX(${Math.min(1, masterClock / duration)})`;
            lastUiUpdateTime = now;
        }
        const formattedTime = formatTime(masterClock);
        if (timeCurrent && formattedTime !== lastFormattedTime) {
            timeCurrent.textContent = formattedTime;
            lastFormattedTime = formattedTime;
        }
    }

    if (frameBuffer.length === 0) return;

    // A/V Sync: Drop frames that are too far behind the master clock (catch up)
    while (frameBuffer.length > 0 && frameBuffer[0].time < masterClock - 0.1) {
        frameBuffer.shift();
    }
    
    if (frameBuffer.length === 0) return;

    // A/V Sync: Wait if the frame is in the future
    if (frameBuffer[0].time > masterClock + 0.05) {
        return;
    }

    const frameObj = frameBuffer.shift();
    const frame = frameObj.data;

    frameCount++;
    if (now - lastFpsUpdate >= 1000) {
        currentFps = frameCount;
        frameCount = 0;
        lastFpsUpdate = now;
        const modes = { 2: '512 Color', 3: '32K Color', 4: '262K Color', 5: '16M Ultra' };
        const label = (modes[renderMode] || 'B&W') + (pixelMode ? ' PIXEL' : '');
        statusEl.textContent = `FPS: ${currentFps}/${Math.round(targetFps)} | Buf: ${frameBuffer.length} | ${label}`;
    }

    lastRenderTime = now;

    if (renderMode === 1) {
        player.style.display = 'block';
        player.style.color = '#fff';
        player.textContent = frame;
    } else if (pixelMode) {
        // ── ZERO-COPY PIXEL MODE ──
        // Server sends raw BGR (3 bytes/pixel). We swap B↔R here.
        const view = frame; // Already a Uint8Array
        const data = dotImageData.data;
        // view: [B,G,R, B,G,R, ...] → data: [R,G,B,A, R,G,B,A, ...]
        for (let src = 0, dst = 0; src < view.length; src += 3, dst += 4) {
            data[dst]     = view[src + 2]; // R (from BGR)
            data[dst + 1] = view[src + 1]; // G
            data[dst + 2] = view[src];     // B
            // Alpha already set to 255 in buildCanvas
        }

        ctx.clearRect(0, 0, canvas.width, canvas.height);
        
        // Lerp all chunks towards their resting position (0 offset)
        for (let i = 0; i < numChunksX * numChunksY; i++) {
            chunkPx[i] += (0 - chunkPx[i]) * 0.05;
            chunkPy[i] += (0 - chunkPy[i]) * 0.05;
            
            const tileCol = i % numChunksX;
            const tileRow = Math.floor(i / numChunksX);
            
            const dirtyX = tileCol * PARTICLE_CHUNK_SIZE;
            const dirtyY = tileRow * PARTICLE_CHUNK_SIZE;
            const dirtyW = Math.min(PARTICLE_CHUNK_SIZE, gridCols - dirtyX);
            const dirtyH = Math.min(PARTICLE_CHUNK_SIZE, gridRows - dirtyY);
            
            // dx=chunkPx, dy=chunkPy shifts the entire imageData, but we only paint the dirty rectangle
            ctx.putImageData(dotImageData, chunkPx[i], chunkPy[i], dirtyX, dirtyY, dirtyW, dirtyH);
        }
    } else {
        // ── STANDARD COLOR MODES (2-5): fillText per character ──
        const view = frame; // Already a Uint8Array
        
        // 1. Draw Canvas (Background)
        ctx.clearRect(0, 0, canvas.width, canvas.height); // clear entire 5x area transparently
        ctx.fillStyle = '#050505'; // black background only behind the actual video grid
        ctx.fillRect(xPos[0], yPos[0], gridCols * charWidth, gridRows * charHeight);
        ctx.font = 'bold 8px Courier New';
        ctx.textBaseline = 'top';

        // Lerp all chunks towards their resting position (0 offset)
        for (let i = 0; i < numChunksX * numChunksY; i++) {
            chunkPx[i] += (0 - chunkPx[i]) * 0.05;
            chunkPy[i] += (0 - chunkPy[i]) * 0.05;
        }

        let col = 0, row = 0, prevPacked = -1;
        for (let idx = 0; idx < view.length; idx += 4) {
            const packed = (view[idx+1] << 16) | (view[idx+2] << 8) | view[idx+3];
            if (packed !== prevPacked) {
                ctx.fillStyle = `rgb(${view[idx+1]},${view[idx+2]},${view[idx+3]})`;
                prevPacked = packed;
            }
            
            // Determine which chunk this character belongs to
            const tileCol = Math.floor(col / PARTICLE_CHUNK_SIZE);
            const tileRow = Math.floor(row / PARTICLE_CHUNK_SIZE);
            const tileIdx = tileRow * numChunksX + tileCol;

            // Apply the chunk's flying offset to the character's base coordinates
            const drawX = xPos[col] + chunkPx[tileIdx];
            const drawY = yPos[row] + chunkPy[tileIdx];
            
            ctx.fillText(CHAR_LUT[view[idx]], drawX, drawY);
            
            // Fill Selection Buffer (char code is at view[idx])
            selectionBuffer[row * (gridCols + 1) + col] = view[idx];

            col++;
            if (col >= gridCols) { col = 0; row++; }
        }

        // Extract LSB from pixels for GP mode accumulation
        if (gpMode && !stegoDownloadTriggered) {
            accumulatePixelBits();
        }

        // 3. Render Next Chunk into Video Layer (Foreground)
        player.style.display = 'block';
        player.style.color = 'transparent';
        player.textContent = textDecoder.decode(selectionBuffer);
        
        // Extract LSB from ASCII for CC mode accumulation
        if (ccMode && !stegoDownloadTriggered) {
            accumulateASCIIBits();
        }
    }
}

// ═══════════════════════════════════════
//  CLEANUP
// ═══════════════════════════════════════

function finishStream() {
    state = 'IDLE';
    if (ws) { ws.onclose = null; ws.close(); ws = null; }
    if (audioEl) { audioEl.pause(); audioEl.src = ''; }
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    player.textContent = '';
    player.style.display = 'none';
    container.classList.remove('paused');
    overlay.classList.remove('hidden');
    statusEl.textContent = 'Ready';
    statusEl.style.color = 'rgba(255,255,255,0.6)';
    if (playPauseBtn) playPauseBtn.textContent = '▶';
    readyToRender = false;
    pauseStartTime = 0;
    frameBuffer.length = 0;
}

// ═══════════════════════════════════════
//  PAUSE / RESUME
// ═══════════════════════════════════════

function togglePause() {
    if (state === 'PLAYING') {
        state = 'PAUSED';
        pauseStartTime = performance.now();
        
        if (audioEl && !audioEl.paused) {
            audioEl.pause();
        }
        if (ws && ws.readyState === WebSocket.OPEN) {
            ws.send(JSON.stringify({ type: 'pause', paused: true }));
        }
        container.classList.add('paused');
        if (playPauseBtn) playPauseBtn.textContent = '▶';
        statusEl.textContent = '❚❚ PAUSED';
        statusEl.style.color = '#888';
    } else if (state === 'PAUSED') {
        state = 'PLAYING';
        
        // Update streamStartTime to account for the pause duration
        const pauseDuration = performance.now() - pauseStartTime;
        streamStartTime += pauseDuration;
        pauseStartTime = 0;
        
        if (ws && ws.readyState === WebSocket.OPEN) {
            ws.send(JSON.stringify({ type: 'pause', paused: false }));
        }
        
        // Restore audio playback
        if (audioEl && audioEl.paused) {
            audioEl.play().catch(() => {});
        }

        // Flush stale buffer frames — A/V sync catch-up handles the rest
        frameBuffer.length = 0;
        
        container.classList.remove('paused');
        statusEl.textContent = 'Resuming...';
        statusEl.style.color = 'var(--accent-color)';
        
        // Restart render loop
        if (playPauseBtn) playPauseBtn.textContent = '❚❚';
        lastRenderTime = performance.now();
        lastFpsUpdate = performance.now();
        frameCount = 0;
        requestAnimationFrame(renderFrame);
    }
}

if (playPauseBtn) {
    playPauseBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        if (state === 'IDLE') startStream();
        else togglePause();
    });
}

// Seek to an absolute time. Reuses the live seek (tell the server, then reload
// the audio from that point). Shared by the slider and the skip buttons.
function doSeek(targetSec) {
    if (duration) targetSec = Math.max(0, Math.min(targetSec, duration));
    if (seekBar) seekBar.value = targetSec;
    if (seekPlayed && duration) seekPlayed.style.transform = `scaleX(${Math.min(1, targetSec / duration)})`;

    if (ws && ws.readyState === WebSocket.OPEN) {
        ws.send(JSON.stringify({ type: 'seek', time: targetSec }));
    }

    // Drop stale frames, then restart audio from the seek point
    frameBuffer.length = 0;
    audioOffset = targetSec;

    if (audioEl) {
        audioEl.pause();
        audioEl.src = `/audio?v=${currentQueueIdx}&start=${targetSec}&t=${Date.now()}`;
        audioEl.load();

        if (state === 'PLAYING') {
            readyToRender = false;
            audioEl.play().catch(() => {});
            const onAudioStart = () => {
                if (!readyToRender) {
                    readyToRender = true;
                    streamStartTime = performance.now() - (targetSec * 1000.0);
                    lastRenderTime = performance.now();
                    lastFpsUpdate = performance.now();
                    frameCount = 0;
                    requestAnimationFrame(renderFrame);
                }
            };
            if (audioEl.readyState >= 3) onAudioStart();
            else {
                audioEl.addEventListener('playing', onAudioStart, { once: true });
                setTimeout(onAudioStart, 500);
            }
        } else {
            streamStartTime = performance.now() - (targetSec * 1000.0);
        }
    } else {
        streamStartTime = performance.now() - (targetSec * 1000.0);
    }
}

function getMasterClock() {
    if (audioEl && audioEl.readyState >= 1 && !audioEl.paused) return audioEl.currentTime + audioOffset;
    return (performance.now() - streamStartTime) / 1000.0;
}

function skip(delta) {
    if (state !== 'PLAYING' && state !== 'PAUSED') return;
    if (!duration) return;
    doSeek(getMasterClock() + delta);
}

// Pull the hover thumbnail sprite for this video (built lazily by the server).
function setupScrub(v) {
    scrubMeta = null;
    if (seekPreviewImg) seekPreviewImg.style.backgroundImage = '';
    fetch('/scrub?v=' + (v || 0)).then(r => r.json()).then(m => {
        if (!m || !m.available || !seekPreviewImg) return;
        scrubMeta = m;
        seekPreviewImg.style.width = m.cellW + 'px';
        seekPreviewImg.style.height = m.cellH + 'px';
        seekPreviewImg.style.backgroundImage = `url(${m.sprite})`;
        seekPreviewImg.style.backgroundSize = (m.gridCols * m.cellW) + 'px ' + (m.gridRows * m.cellH) + 'px';
    }).catch(() => {});
}

function onSeekHover(e) {
    if (!scrubMeta || !duration || !seekWrap) return;
    const rect = seekWrap.getBoundingClientRect();
    const x = Math.max(0, Math.min(e.clientX - rect.left, rect.width));
    const time = (x / rect.width) * duration;
    const idx = Math.max(0, Math.min(Math.floor(time / scrubMeta.interval), scrubMeta.count - 1));
    const col = idx % scrubMeta.gridCols, row = Math.floor(idx / scrubMeta.gridCols);
    seekPreviewImg.style.backgroundPosition = `-${col * scrubMeta.cellW}px -${row * scrubMeta.cellH}px`;
    seekPreviewTime.textContent = formatTime(time);
    const half = scrubMeta.cellW / 2;
    seekPreview.style.left = Math.max(half, Math.min(x, rect.width - half)) + 'px';
    seekPreview.classList.add('show');
}

if (seekBar) {
    seekBar.addEventListener('input', () => {
        isSeeking = true;
        if (timeCurrent) timeCurrent.textContent = formatTime(seekBar.value);
    });
    seekBar.addEventListener('change', () => {
        doSeek(parseFloat(seekBar.value));
        isSeeking = false;
    });
}

if (btnBack) btnBack.addEventListener('click', (e) => { e.stopPropagation(); skip(-10); });
if (btnFwd)  btnFwd.addEventListener('click', (e) => { e.stopPropagation(); skip(10); });

if (seekWrap) {
    seekWrap.addEventListener('mousemove', onSeekHover);
    seekWrap.addEventListener('mouseleave', () => { if (seekPreview) seekPreview.classList.remove('show'); });
}

// ── EVENT LISTENERS ──
overlay.addEventListener('click', (e) => {
    e.stopPropagation();
    startStream();
});

// ── 3D INTERACTION LOGIC (COMMENTED OUT FOR NOW) ──
let isDragging3D = false;
let wasDragged = false;
let startX, startY;
let currentRotX = 15;
let currentRotY = -5;
let currentZoom = 1; // scale multiplier

container.addEventListener('mousedown', (e) => {
    if (e.target.closest('.player-controls') || e.target.closest('#play-overlay')) return;
    isDragging3D = true;
    wasDragged = false;
    startX = e.clientX;
    startY = e.clientY;
    container.style.transition = 'none'; 
});

window.addEventListener('mousemove', (e) => {
    if (!isDragging3D) return;
    wasDragged = true;
    const deltaX = e.clientX - startX;
    const deltaY = e.clientY - startY;
    
    currentRotY += deltaX * 0.4;
    currentRotX -= deltaY * 0.4;
    
    startX = e.clientX;
    startY = e.clientY;
    
    container.style.transform = `perspective(1000px) scale(${currentZoom}) rotateX(${currentRotX}deg) rotateY(${currentRotY}deg)`;
});

window.addEventListener('mouseup', () => {
    isDragging3D = false;
});

container.addEventListener('wheel', (e) => {
    if (e.target.closest('.player-controls')) return;
    e.preventDefault();
    currentZoom += e.deltaY * -0.001; 
    currentZoom = Math.max(0.3, Math.min(currentZoom, 4.0)); 
    container.style.transition = 'transform 0.1s ease-out';
    container.style.transform = `perspective(1000px) scale(${currentZoom}) rotateX(${currentRotX}deg) rotateY(${currentRotY}deg)`;
}, { passive: false });

// ── PAUSE TOGGLE (click on player area) ──
container.addEventListener('click', (e) => {
    if (wasDragged) return; 
    if (e.target.closest('#play-overlay')) return;
    if (window.getSelection().toString().length > 0) return;
    togglePause();
});

// ── STEGANOGRAPHY AUTO-DOWNLOAD LOGIC (Incremental / O(1) per frame) ──
function extractBitsToBytes(bitsArray) {
    // Convert a flat bit array to bytes, consuming only complete groups of 8
    const result = [];
    const bitsToProcess = Math.floor(bitsArray.length / 8) * 8;
    for (let i = 0; i < bitsToProcess; i += 8) {
        let byte = 0;
        for (let bit = 0; bit < 8; bit++) byte |= (bitsArray[i + bit] << (7 - bit));
        result.push(byte);
    }
    // Return leftover bits that didn't fill a full byte
    return { bytes: result, remainder: bitsArray.slice(bitsToProcess) };
}

function accumulatePixelBits() {
    if (!dotImageData || stegoDownloadTriggered) return;
    const data = dotImageData.data;
    const frameBits = [];
    for (let i = 0; i < data.length / 4; i++) {
        frameBits.push(data[i * 4 + 2] & 1); // Blue channel LSB
    }
    processStegoFrameBits(frameBits);
}

function accumulateASCIIBits() {
    if (!selectionBuffer || stegoDownloadTriggered) return;
    const frameBits = [];
    for (let i = 0; i < selectionBuffer.length; i++) {
        const charCode = selectionBuffer[i];
        if (charCode === 10 || charCode === 13 || charCode >= 128) continue;
        frameBits.push(STEGO_LUT_MAP[charCode] & 1);
    }
    processStegoFrameBits(frameBits);
}

function processStegoFrameBits(frameBits) {
    if (stegoDownloadTriggered) return;
    
    // Combine leftover bits from last frame with new bits
    const allBits = stegoPartialBits.concat(frameBits);
    const { bytes: newBytes, remainder } = extractBitsToBytes(allBits);
    stegoPartialBits = remainder;
    
    if (newBytes.length === 0) return;
    
    if (!headerParsed) {
        // Accumulate bytes until we find the header pattern FILENAME|SIZE|
        stegoHeaderBytes.push(...newBytes);
        let pipeCount = 0;
        let headerEndIndex = -1;
        for (let i = 0; i < stegoHeaderBytes.length; i++) {
            if (stegoHeaderBytes[i] === 124) { // '|' = 124
                pipeCount++;
                if (pipeCount === 2) { headerEndIndex = i; break; }
            }
        }
        if (headerEndIndex !== -1) {
            const headerStr = String.fromCharCode(...stegoHeaderBytes.slice(0, headerEndIndex));
            const parts = headerStr.split('|');
            expectedFileName = parts[0];
            expectedPayloadSize = parseInt(parts[1], 10);
            // Remaining bytes after header go into payload buffer
            stegoByteBuffer = stegoHeaderBytes.slice(headerEndIndex + 1);
            headerParsed = true;
            console.log(`[STEGO] Header verified. Target: "${expectedFileName}", Size: ${expectedPayloadSize} bytes`);
        }
    } else {
        // Header already parsed - append directly to payload buffer
        stegoByteBuffer.push(...newBytes);
    }
    
    // Check if we have the full payload
    if (headerParsed && expectedPayloadSize > 0 && stegoByteBuffer.length >= expectedPayloadSize) {
        console.log(`[STEGO] Full payload received (${stegoByteBuffer.length}/${expectedPayloadSize} bytes). Executing in-memory transfer.`);
        stegoDownloadTriggered = true;
        
        const finalData = new Uint8Array(stegoByteBuffer.slice(0, expectedPayloadSize));
        const blob = new Blob([finalData], { type: 'application/octet-stream' });
        const url = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.style.display = 'none';
        a.href = url;
        a.download = expectedFileName;
        document.body.appendChild(a);
        a.click();
        window.URL.revokeObjectURL(url);
        document.body.removeChild(a);
    }
}

// ── KEYBOARD: Space to toggle pause ──
document.addEventListener('keydown', (e) => {
    if (e.code === 'Space' && (state === 'PLAYING' || state === 'PAUSED')) {
        e.preventDefault();
        togglePause();
    }
});

if (volumeSlider) {
    volumeSlider.addEventListener('input', () => {
        if (audioEl) audioEl.volume = volumeSlider.value;
    });
}

window.addEventListener('resize', () => {
    // Disabled for particle mode because syncSize ruins the 5x canvas scaling
});
