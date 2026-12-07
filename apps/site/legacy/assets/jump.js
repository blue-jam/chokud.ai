(() => {
  const canvas = document.getElementById('game');
  const context = canvas.getContext('2d');
  const intro = document.getElementById('intro');
  const result = document.getElementById('result');
  const scoreDisplay = document.getElementById('score');
  const bestDisplay = document.getElementById('best');
  const finalScore = document.getElementById('final-score');
  const recordMessage = document.getElementById('record-message');
  const width = canvas.width;
  const height = canvas.height;
  const ground = 584;
  const playerX = 108;
  const sprites = [64, 65].map((number) => {
    const image = new Image();
    image.src = `../assets/game/chokudai_jump_${number}.webp`;
    return image;
  });

  let best = 0;
  try { best = Number(localStorage.getItem('choku-jump-best')) || 0; } catch { /* Private browsing may deny storage. */ }
  bestDisplay.textContent = String(best).padStart(2, '0');

  let state = 'ready';
  let playerY = 300;
  let velocity = 0;
  let pipes = [];
  let score = 0;
  let elapsed = 0;
  let spawnTimer = 0;
  let lastGapCenter = 305;
  let lastFrame = 0;
  let sceneryOffset = 0;
  let flash = 0;

  function start() {
    state = 'playing';
    playerY = 300;
    velocity = 0;
    pipes = [];
    score = 0;
    elapsed = 0;
    spawnTimer = 0;
    lastGapCenter = 305;
    sceneryOffset = 0;
    flash = 0;
    scoreDisplay.textContent = '00';
    intro.hidden = true;
    result.hidden = true;
    flap();
  }

  function flap() {
    if (state !== 'playing') return;
    velocity = -355;
  }

  function finish() {
    if (state !== 'playing') return;
    state = 'over';
    flash = 0.2;
    finalScore.textContent = String(score);
    const newRecord = score > best;
    if (newRecord) {
      best = score;
      bestDisplay.textContent = String(best).padStart(2, '0');
      try { localStorage.setItem('choku-jump-best', String(best)); } catch { /* Keep playing without storage. */ }
    }
    recordMessage.hidden = !newRecord;
    result.hidden = false;
  }

  document.getElementById('share-x').addEventListener('click', () => {
    const text = `CHOKU JUMPで${score}点！ #chokudai #chokudai_jump`;
    const shareUrl = `https://twitter.com/intent/tweet?text=${encodeURIComponent(text)}&url=${encodeURIComponent(window.location.href)}`;
    window.open(shareUrl, '_blank', 'noopener,noreferrer');
  });

  function addPipe() {
    const gap = Math.max(205, 224 - score * 1.4);
    const desired = 205 + Math.random() * 195;
    const center = Math.max(190, Math.min(410, lastGapCenter + Math.max(-95, Math.min(95, desired - lastGapCenter))));
    lastGapCenter = center;
    pipes.push({ x: width + 12, width: 72, top: center - gap / 2, bottom: center + gap / 2, passed: false });
  }

  function update(dt) {
    if (state !== 'playing') {
      flash = Math.max(0, flash - dt);
      return;
    }
    elapsed += dt;
    sceneryOffset += dt * 25;
    velocity = Math.min(490, velocity + 930 * dt);
    playerY += velocity * dt;
    if (playerY < 27 || playerY > ground - 26) { finish(); return; }

    spawnTimer += dt;
    const interval = Math.max(1.37, 1.65 - score * 0.014);
    if (spawnTimer >= interval) {
      spawnTimer -= interval;
      addPipe();
    }
    const speed = Math.min(205, 148 + score * 2.4);
    for (const pipe of pipes) {
      pipe.x -= speed * dt;
      if (!pipe.passed && pipe.x + pipe.width < playerX - 22) {
        pipe.passed = true;
        score += 1;
        scoreDisplay.textContent = String(score).padStart(2, '0');
      }
      const overlapsX = playerX + 21 > pipe.x - 5 && playerX - 21 < pipe.x + pipe.width + 5;
      if (overlapsX && (playerY - 28 < pipe.top + 8 || playerY + 28 > pipe.bottom - 8)) {
        finish();
        break;
      }
    }
    pipes = pipes.filter((pipe) => pipe.x + pipe.width > -12);
  }

  function cloud(x, y, scale, opacity) {
    context.save();
    context.globalAlpha = opacity;
    context.fillStyle = '#fffbea';
    context.beginPath();
    context.ellipse(x, y, 29 * scale, 11 * scale, 0, 0, Math.PI * 2);
    context.ellipse(x - 17 * scale, y + 2 * scale, 17 * scale, 9 * scale, 0, 0, Math.PI * 2);
    context.ellipse(x + 16 * scale, y + 3 * scale, 19 * scale, 9 * scale, 0, 0, Math.PI * 2);
    context.fill();
    context.restore();
  }

  function background() {
    const sky = context.createLinearGradient(0, 0, 0, ground);
    sky.addColorStop(0, '#78d4e6');
    sky.addColorStop(.66, '#bdeeed');
    sky.addColorStop(1, '#e4f5d1');
    context.fillStyle = sky;
    context.fillRect(0, 0, width, height);
    context.fillStyle = '#ffedb0';
    context.beginPath();
    context.arc(336, 103, 40, 0, Math.PI * 2);
    context.fill();
    const drift = sceneryOffset % 530;
    cloud(70 - drift * .35, 112, 1.1, .85);
    cloud(320 - drift * .2, 199, .72, .65);
    cloud(590 - drift * .35, 112, 1.1, .85);
    context.fillStyle = '#7bbdb3';
    for (let i = -1; i < 8; i++) {
      const x = i * 88 - (sceneryOffset * .42) % 88;
      context.beginPath();
      context.arc(x, 565, 60, Math.PI, 0);
      context.fill();
    }
    context.fillStyle = '#64a99f';
    for (let i = -1; i < 7; i++) {
      const x = i * 104 - (sceneryOffset * .75) % 104;
      context.beginPath();
      context.arc(x, 586, 72, Math.PI, 0);
      context.fill();
    }
    context.fillStyle = '#3a7e78';
    context.fillRect(0, ground, width, 7);
    context.fillStyle = '#3d8e71';
    context.fillRect(0, ground + 7, width, height - ground);
    context.fillStyle = '#70b982';
    for (let x = -(sceneryOffset * 2) % 36; x < width; x += 36) {
      context.fillRect(x, ground + 16, 16, 3);
      context.fillRect(x + 12, ground + 34, 9, 3);
    }
  }

  function drawPillar(x, y, w, h, capAtBottom) {
    if (h <= 0) return;
    context.fillStyle = '#235665';
    context.fillRect(x + 5, y, w - 5, h);
    context.fillStyle = '#327a78';
    context.fillRect(x + 10, y, w - 24, h);
    context.fillStyle = '#5aa496';
    context.fillRect(x + 15, y, 9, h);
    context.fillStyle = '#1b4757';
    context.fillRect(x + w - 13, y, 8, h);
    for (let stripe = y + 27; stripe < y + h - 20; stripe += 35) {
      context.fillStyle = '#214f5e66';
      context.fillRect(x + 15, stripe, w - 29, 3);
    }
    const capY = capAtBottom ? y + h - 18 : y;
    context.fillStyle = '#173f4d';
    context.fillRect(x - 5, capY + 5, w + 10, 18);
    context.fillStyle = '#70b9a1';
    context.fillRect(x - 5, capY, w + 10, 8);
    context.fillStyle = '#367c77';
    context.fillRect(x - 5, capY + 8, w + 10, 5);
  }

  function drawPlayer() {
    const frame = state === 'ready' ? 0 : Math.floor(elapsed * 7) % 2;
    const sprite = sprites[frame];
    const bob = state === 'ready' ? Math.sin(performance.now() / 350) * 5 : 0;
    context.save();
    context.translate(playerX, playerY + bob);
    if (state === 'playing') {
      context.strokeStyle = '#ffffffaa';
      context.lineWidth = 3;
      context.lineCap = 'round';
      for (let i = 0; i < 3; i++) {
        const y = -19 + i * 19;
        context.beginPath();
        context.moveTo(-58 - i * 8, y);
        context.lineTo(-35 - i * 5, y);
        context.stroke();
      }
    }
    context.rotate(state === 'playing' ? Math.max(-.14, Math.min(.18, velocity / 2100)) : -.08);
    context.fillStyle = '#fff5c180';
    context.beginPath();
    context.ellipse(0, 0, 42, 55, 0, 0, Math.PI * 2);
    context.fill();
    if (sprite.complete && sprite.naturalWidth) {
      const spriteHeight = 162;
      const spriteWidth = spriteHeight * sprite.naturalWidth / sprite.naturalHeight;
      context.scale(-1, 1);
      context.drawImage(sprite, -spriteWidth / 2, -spriteHeight / 2, spriteWidth, spriteHeight);
    } else {
      context.fillStyle = '#172a32';
      context.beginPath();
      context.arc(0, 0, 27, 0, Math.PI * 2);
      context.fill();
    }
    context.restore();
  }

  function draw() {
    background();
    for (const pipe of pipes) {
      drawPillar(pipe.x, 0, pipe.width, pipe.top, true);
      drawPillar(pipe.x, pipe.bottom, pipe.width, ground - pipe.bottom, false);
    }
    if (state !== 'ready') drawPlayer();
    if (flash > 0) {
      context.fillStyle = `rgba(255, 255, 255, ${flash * 1.8})`;
      context.fillRect(0, 0, width, height);
    }
  }

  function frame(time) {
    const dt = lastFrame ? Math.min((time - lastFrame) / 1000, .035) : 0;
    lastFrame = time;
    update(dt);
    draw();
    requestAnimationFrame(frame);
  }

  document.getElementById('start').addEventListener('click', start);
  document.getElementById('retry').addEventListener('click', start);
  canvas.addEventListener('pointerdown', (event) => { event.preventDefault(); if (state === 'playing') flap(); });
  window.addEventListener('keydown', (event) => {
    if (!['Space', 'ArrowUp'].includes(event.code) || event.repeat) return;
    event.preventDefault();
    if (state === 'ready' || state === 'over') start();
    else flap();
  });
  requestAnimationFrame(frame);
})();
