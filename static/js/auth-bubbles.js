(function () {
    'use strict';

    var canvas = document.getElementById('auth-bubbles-canvas');
    if (!canvas) return;
    var ctx = canvas.getContext('2d');
    if (!ctx) return;

    var reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)');
    var BUBBLE_COUNT = 15;
    var REPEL_RADIUS = 50;
    var POP_PAD = 12;

    var THEMES = {
        light: {
            fill0: 'rgba(255,255,255,0.9)',
            fill1: 'rgba(179,229,252,0.5)',
            rim: 'rgba(100,181,246,0.65)',
            rimWidth: 1.2,
            hlAlpha: 0.85
        },
        dark: {
            fill0: 'rgba(255,255,255,0.55)',
            fill1: 'rgba(100,181,246,0.28)',
            rim: 'rgba(144,202,249,0.85)',
            rimWidth: 1.4,
            hlAlpha: 0.95
        }
    };

    function themeName() {
        var t = document.documentElement.getAttribute('data-theme');
        return (t === 'dark' || t === 'slate') ? 'dark' : 'light';
    }

    var colors = THEMES[themeName()];
    var dpr = Math.max(1, window.devicePixelRatio || 1);
    var width = 0;
    var height = 0;
    var bubbles = [];
    var pops = [];
    var rafId = null;

    function rand(min, max) {
        return min + Math.random() * (max - min);
    }

    function makeBubble(anywhere) {
        return {
            x: rand(0, width),
            y: anywhere ? rand(0, height) : height + rand(10, 40),
            r: rand(8, 26),
            speed: rand(0.25, 0.6),
            phase: rand(0, Math.PI * 2),
            wobble: rand(2, 8),
            alpha: rand(0.25, 0.6),
            alive: true
        };
    }

    function resize() {
        width = window.innerWidth;
        height = window.innerHeight;
        canvas.width = Math.round(width * dpr);
        canvas.height = Math.round(height * dpr);
        ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    }

    function drawBubble(b) {
        var x = b.x + Math.sin(performance.now() * 0.001 + b.phase) * b.wobble;
        var y = b.y;
        ctx.beginPath();
        ctx.arc(x, y, b.r, 0, Math.PI * 2);
        var g = ctx.createRadialGradient(x - b.r * 0.35, y - b.r * 0.35, b.r * 0.1, x, y, b.r);
        g.addColorStop(0, colors.fill0);
        g.addColorStop(1, colors.fill1);
        ctx.globalAlpha = b.alpha;
        ctx.fillStyle = g;
        ctx.fill();
        ctx.globalAlpha = Math.min(1, b.alpha + 0.15);
        ctx.strokeStyle = colors.rim;
        ctx.lineWidth = colors.rimWidth;
        ctx.stroke();
        ctx.beginPath();
        ctx.arc(x - b.r * 0.4, y - b.r * 0.4, b.r * 0.28, 0, Math.PI * 2);
        ctx.globalAlpha = colors.hlAlpha;
        ctx.fillStyle = '#ffffff';
        ctx.fill();
        ctx.globalAlpha = 1;
    }

    function frame() {
        rafId = null;
        ctx.clearRect(0, 0, width, height);
        var i;
        for (i = 0; i < bubbles.length; i++) {
            var b = bubbles[i];
            if (!b.alive) continue;
            b.y -= b.speed;
            if (b.y + b.r < 0) {
                b.y = height + b.r;
                b.x = rand(0, width);
            }
            drawBubble(b);
        }
        for (i = pops.length - 1; i >= 0; i--) {
            var p = pops[i];
            p.r += 2.6;
            p.alpha -= 0.07;
            if (p.alpha <= 0) {
                pops.splice(i, 1);
                continue;
            }
            drawBubble(p);
        }
        schedule();
    }

    function schedule() {
        if (rafId === null && !document.hidden) {
            rafId = requestAnimationFrame(frame);
        }
    }

    function stop() {
        if (rafId !== null) {
            cancelAnimationFrame(rafId);
            rafId = null;
        }
    }

    function staticFrame() {
        stop();
        ctx.clearRect(0, 0, width, height);
        for (var i = 0; i < bubbles.length; i++) {
            if (bubbles[i].alive) drawBubble(bubbles[i]);
        }
    }

    function onMove(e) {
        for (var i = 0; i < bubbles.length; i++) {
            var b = bubbles[i];
            if (!b.alive) continue;
            var dx = b.x - e.clientX;
            var dy = b.y - e.clientY;
            var d = Math.sqrt(dx * dx + dy * dy);
            if (d < REPEL_RADIUS && d > 0.01) {
                var push = (REPEL_RADIUS - d) / REPEL_RADIUS * 3;
                b.x += (dx / d) * push;
                b.y += (dy / d) * push;
            }
        }
    }

    function onClick(e) {
        for (var i = 0; i < bubbles.length; i++) {
            var b = bubbles[i];
            if (!b.alive) continue;
            var dx = b.x - e.clientX;
            var dy = b.y - e.clientY;
            var hit = b.r + POP_PAD;
            if (dx * dx + dy * dy < hit * hit) {
                b.alive = false;
                pops.push({x: b.x, y: b.y, r: b.r * 0.5, alpha: 0.7, wobble: 0, phase: 0});
                setTimeout((function (bb) {
                    return function () {
                        bb.alive = true;
                        bb.y = height + bb.r;
                        bb.x = rand(0, width);
                    };
                })(b), rand(1800, 3300));
            }
        }
    }

    function applyMotionPref() {
        if (reducedMotion.matches) {
            window.removeEventListener('mousemove', onMove);
            window.removeEventListener('click', onClick);
            pops.length = 0;
            staticFrame();
        } else {
            window.addEventListener('mousemove', onMove);
            window.addEventListener('click', onClick);
            schedule();
        }
    }

    resize();
    for (var i = 0; i < BUBBLE_COUNT; i++) {
        bubbles.push(makeBubble(true));
    }

    new MutationObserver(function () {
        colors = THEMES[themeName()];
        if (reducedMotion.matches) staticFrame();
    }).observe(document.documentElement, {attributes: true, attributeFilter: ['data-theme']});

    window.addEventListener('resize', function () {
        resize();
        if (reducedMotion.matches) staticFrame();
    });
    document.addEventListener('visibilitychange', function () {
        if (document.hidden) {
            stop();
        } else if (!reducedMotion.matches) {
            schedule();
        }
    });
    if (reducedMotion.addEventListener) {
        reducedMotion.addEventListener('change', applyMotionPref);
    } else if (reducedMotion.addListener) {
        reducedMotion.addListener(applyMotionPref);
    }

    applyMotionPref();
})();
