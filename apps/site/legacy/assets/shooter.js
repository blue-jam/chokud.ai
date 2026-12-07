(() => {
  const canvas = document.getElementById('game');
  const ctx = canvas.getContext('2d');
  const intro = document.getElementById('intro');
  const result = document.getElementById('result');
  const W = 420, H = 680;
  const bossImage = new Image();
  bossImage.src = '../assets/game/chokudai_005.webp';
  const keys = new Set();
  const stars = Array.from({ length: 55 }, () => ({ x: Math.random() * W, y: Math.random() * H, r: Math.random() * 1.5 + .4, speed: Math.random() * 30 + 12 }));
  let state = 'intro', previousTime = 0, elapsed = 0, player, boss, shots, enemyShots, particles, shotClock, attackClock, wave, score, pointerActive = false;

  function reset() {
    elapsed = 0; shotClock = 0; attackClock = 1.1; wave = 0; score = 0;
    player = { x: W / 2, y: H - 77, radius: 13, lives: 3, invulnerable: 0 };
    boss = { x: W / 2, y: 124, hp: 100, maxHp: 100, flash: 0 };
    shots = []; enemyShots = []; particles = [];
    keys.clear(); pointerActive = false;
    updateHud();
  }

  function updateHud() {
    document.getElementById('boss-health').style.width = `${Math.max(0, boss.hp)}%`;
    document.getElementById('boss-percent').textContent = `${Math.max(0, boss.hp)}%`;
    document.getElementById('lives').textContent = '♥ '.repeat(player.lives).trim() || '—';
    document.getElementById('score').textContent = String(score).padStart(6, '0');
  }

  function start() {
    reset(); state = 'playing'; intro.hidden = true; result.hidden = true;
    previousTime = performance.now();
  }

  function finish(won) {
    state = won ? 'win' : 'gameover';
    const label = document.getElementById('result-label');
    const title = document.getElementById('result-title');
    label.textContent = won ? 'ACCEPTED' : 'GAME OVER';
    title.textContent = won ? '勝利！' : 'AC、そのまさかだよ';
    document.getElementById('result-score').textContent = `SCORE ${String(score).padStart(6, '0')}`;
    document.getElementById('result-photo').hidden = won;
    document.getElementById('win-photos').hidden = !won;
    result.classList.toggle('result--win', won);
    result.hidden = false;
    document.getElementById('retry').focus({ preventScroll: true });
  }

  document.getElementById('share-x').addEventListener('click', () => {
    const resultText = state === 'win' ? 'クリア' : 'ゲームオーバー';
    const clearTime = state === 'win' ? ` TIME ${elapsed.toFixed(1)}s` : '';
    const text = `VS. chokudai ${resultText}！${clearTime} SCORE ${String(score).padStart(6, '0')} #chokudai #chokudai_shooter`;
    const shareUrl = `https://twitter.com/intent/tweet?text=${encodeURIComponent(text)}&url=${encodeURIComponent(window.location.href)}`;
    window.open(shareUrl, '_blank', 'noopener,noreferrer');
  });

  function aimAtPlayer(x, y, speed, spread = 0) {
    const angle = Math.atan2(player.y - y, player.x - x) + spread;
    enemyShots.push({ x, y, vx: Math.cos(angle) * speed, vy: Math.sin(angle) * speed, r: 6 });
  }

  function attack() {
    const x = boss.x, y = boss.y + 72;
    if (wave % 4 === 3) {
      for (let i = -3; i <= 3; i++) {
        enemyShots.push({ x, y, vx: i * 54, vy: 175 + Math.abs(i) * 8, r: 6 });
      }
    } else {
      for (const spread of [-.23, 0, .23]) aimAtPlayer(x, y, 205, spread);
    }
    wave++;
  }

  function burst(x, y, color, count) {
    for (let i = 0; i < count; i++) {
      const a = Math.random() * Math.PI * 2, speed = 40 + Math.random() * 120;
      particles.push({ x, y, vx: Math.cos(a) * speed, vy: Math.sin(a) * speed, life: .3 + Math.random() * .35, color });
    }
  }

  function update(dt) {
    elapsed += dt;
    boss.x = W / 2 + Math.sin(elapsed * 1.2) * 118 + Math.sin(elapsed * .37) * 24;
    boss.flash = Math.max(0, boss.flash - dt);
    player.invulnerable = Math.max(0, player.invulnerable - dt);
    if (!pointerActive) {
      const dx = (keys.has('ArrowRight') || keys.has('d') ? 1 : 0) - (keys.has('ArrowLeft') || keys.has('a') ? 1 : 0);
      const dy = (keys.has('ArrowDown') || keys.has('s') ? 1 : 0) - (keys.has('ArrowUp') || keys.has('w') ? 1 : 0);
      const scale = dx && dy ? Math.SQRT1_2 : 1;
      player.x += dx * 310 * scale * dt; player.y += dy * 310 * scale * dt;
    }
    player.x = Math.max(20, Math.min(W - 20, player.x));
    player.y = Math.max(H * .45, Math.min(H - 25, player.y));

    shotClock -= dt;
    while (shotClock <= 0) {
      shots.push({ x: player.x, y: player.y - 20 });
      shotClock += .13;
    }
    attackClock -= dt;
    if (attackClock <= 0) { attack(); attackClock = Math.max(.58, 1.05 - elapsed * .007); }

    for (let i = shots.length - 1; i >= 0; i--) {
      const b = shots[i]; b.y -= 650 * dt;
      if (b.y < -20) { shots.splice(i, 1); continue; }
      if (Math.abs(b.x - boss.x) < 55 && b.y > boss.y - 68 && b.y < boss.y + 63) {
        shots.splice(i, 1); boss.hp = Math.max(0, boss.hp - 1); boss.flash = .09; score += 100;
        if (Math.random() < .25) burst(b.x, b.y, '#ffe2a3', 3);
        updateHud();
        if (boss.hp <= 0) { burst(boss.x, boss.y, '#ffe2a3', 45); finish(true); return; }
      }
    }
    for (let i = enemyShots.length - 1; i >= 0; i--) {
      const b = enemyShots[i]; b.x += b.vx * dt; b.y += b.vy * dt;
      if (b.y > H + 20 || b.x < -20 || b.x > W + 20) { enemyShots.splice(i, 1); continue; }
      const distance = Math.hypot(b.x - player.x, b.y - player.y);
      if (distance < player.radius + b.r - 2 && player.invulnerable <= 0) {
        enemyShots.splice(i, 1); player.lives--; player.invulnerable = 1.5;
        burst(player.x, player.y, '#80f4e9', 22); updateHud();
        if (player.lives <= 0) { finish(false); return; }
      }
    }
    for (let i = particles.length - 1; i >= 0; i--) {
      const p = particles[i]; p.x += p.vx * dt; p.y += p.vy * dt; p.life -= dt;
      if (p.life <= 0) particles.splice(i, 1);
    }
  }

  function draw() {
    ctx.clearRect(0, 0, W, H);
    const bg = ctx.createLinearGradient(0, 0, 0, H);
    bg.addColorStop(0, '#101e37'); bg.addColorStop(1, '#071325');
    ctx.fillStyle = bg; ctx.fillRect(0, 0, W, H);
    ctx.strokeStyle = '#2d536a55'; ctx.lineWidth = 1;
    for (let x = 20; x < W; x += 40) { ctx.beginPath(); ctx.moveTo(x, 0); ctx.lineTo(x, H); ctx.stroke(); }
    for (let y = 0; y < H; y += 40) { ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(W, y); ctx.stroke(); }
    for (const star of stars) {
      const y = (star.y + elapsed * star.speed) % H;
      ctx.fillStyle = '#b5e7ed88'; ctx.fillRect(star.x, y, star.r, star.r);
    }

    if (state === 'intro') return;
    ctx.save();
    ctx.shadowBlur = 26; ctx.shadowColor = boss.flash ? '#fff' : '#ffba7755';
    ctx.fillStyle = boss.flash ? '#fff4d1' : '#f5a96c';
    roundRect(boss.x - 62, boss.y - 76, 124, 148, 11); ctx.fill();
    ctx.restore();
    ctx.save();
    roundRect(boss.x - 57, boss.y - 71, 114, 138, 7); ctx.clip();
    if (bossImage.complete && bossImage.naturalWidth) {
      const sourceHeight = bossImage.naturalWidth * 138 / 114;
      ctx.drawImage(bossImage, 0, 0, bossImage.naturalWidth, sourceHeight, boss.x - 57, boss.y - 71, 114, 138);
    } else { ctx.fillStyle = '#dae3e7'; ctx.fillRect(boss.x - 57, boss.y - 71, 114, 138); }
    if (boss.flash) { ctx.fillStyle = '#fff8'; ctx.fillRect(boss.x - 57, boss.y - 71, 114, 138); }
    ctx.restore();
    ctx.fillStyle = '#08111e'; ctx.font = 'bold 11px ui-monospace, monospace'; ctx.textAlign = 'center';
    ctx.fillText('chokudai', boss.x, boss.y + 63);

    for (const b of shots) {
      ctx.shadowBlur = 15; ctx.shadowColor = '#74fff0'; ctx.fillStyle = '#a9fff5';
      roundRect(b.x - 3, b.y - 13, 6, 18, 3); ctx.fill();
    }
    ctx.shadowBlur = 0;
    for (const b of enemyShots) {
      ctx.beginPath(); ctx.arc(b.x, b.y, b.r + 3, 0, Math.PI * 2); ctx.fillStyle = '#ff735066'; ctx.fill();
      ctx.beginPath(); ctx.arc(b.x, b.y, b.r, 0, Math.PI * 2); ctx.fillStyle = '#ffd071'; ctx.fill();
      ctx.beginPath(); ctx.arc(b.x, b.y, 2, 0, Math.PI * 2); ctx.fillStyle = '#fff5c4'; ctx.fill();
    }
    if (player.invulnerable <= 0 || Math.floor(elapsed * 12) % 2 === 0) {
      ctx.save(); ctx.translate(player.x, player.y);
      ctx.shadowBlur = 20; ctx.shadowColor = '#59f6e4';
      ctx.fillStyle = '#65e8dc'; ctx.beginPath(); ctx.moveTo(0, -20); ctx.lineTo(16, 15); ctx.lineTo(0, 7); ctx.lineTo(-16, 15); ctx.closePath(); ctx.fill();
      ctx.shadowBlur = 0; ctx.fillStyle = '#fff'; ctx.beginPath(); ctx.arc(0, 0, 4, 0, Math.PI * 2); ctx.fill();
      ctx.fillStyle = '#f8a769'; ctx.fillRect(-9, 14, 5, 9 + Math.sin(elapsed * 30) * 3); ctx.fillRect(4, 14, 5, 9 + Math.sin(elapsed * 30) * 3);
      ctx.restore();
    }
    for (const p of particles) { ctx.globalAlpha = Math.max(0, p.life * 2); ctx.fillStyle = p.color; ctx.fillRect(p.x, p.y, 3, 3); }
    ctx.globalAlpha = 1;
  }

  function roundRect(x, y, w, h, r) {
    ctx.beginPath(); ctx.roundRect(x, y, w, h, r);
  }

  function loop(time) {
    const dt = Math.min((time - previousTime) / 1000 || 0, .033);
    previousTime = time;
    if (state === 'playing') update(dt);
    draw();
    requestAnimationFrame(loop);
  }

  function movePointer(event) {
    const rect = canvas.getBoundingClientRect();
    const x = (event.clientX - rect.left) * W / rect.width;
    const y = (event.clientY - rect.top) * H / rect.height;
    player.x = Math.max(20, Math.min(W - 20, x));
    player.y = Math.max(H * .45, Math.min(H - 25, y));
  }
  canvas.addEventListener('pointerdown', event => {
    if (state !== 'playing') return;
    pointerActive = true; canvas.setPointerCapture(event.pointerId); movePointer(event);
  });
  canvas.addEventListener('pointermove', event => {
    if (state !== 'playing') return;
    if (event.pointerType === 'mouse' || pointerActive) movePointer(event);
  });
  canvas.addEventListener('pointerup', () => { pointerActive = false; });
  canvas.addEventListener('pointercancel', () => { pointerActive = false; });
  document.addEventListener('keydown', event => {
    if (['ArrowUp', 'ArrowDown', 'ArrowLeft', 'ArrowRight', ' '].includes(event.key) && state === 'playing') event.preventDefault();
    keys.add(event.key.length === 1 ? event.key.toLowerCase() : event.key);
  });
  document.addEventListener('keyup', event => keys.delete(event.key.length === 1 ? event.key.toLowerCase() : event.key));
  window.addEventListener('blur', () => { keys.clear(); pointerActive = false; });
  document.addEventListener('visibilitychange', () => { previousTime = performance.now(); });
  document.getElementById('start').addEventListener('click', start);
  document.getElementById('retry').addEventListener('click', start);
  reset(); requestAnimationFrame(loop);
})();
