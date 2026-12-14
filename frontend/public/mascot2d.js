/* ============================================================
   mascot2d.js —— 系统吉祥物「知麟」2D 回退版（WebGL 不可用时使用）
   - 直接使用三视图参考图抠出的透明底素材（static/mascot/*.png），画面与设计图 1:1 一致
   - 正 / 侧 / 背三视角按朝向切换，侧面素材按转向自动镜像
   - 分层动画：每张素材按脖子切成「头 / 身体」两层，头部可独立点头、歪头、起伏
   - 三端服装不同、动作不同（每端 4 个）+ idle/thinking/happy/error 情绪
   - 动作带特效：星光、对话气泡、问号、音符、扫描光束、审批对勾、告警三角、扩散环
   依赖：three.min.js（需先引入）
   暴露：window.Mascot = { create(opts), preload(), avatar(role), ROLES, ACTIONS }
   ============================================================ */
(function (global) {
  "use strict";
  var THREE = global.THREE;
  if (!THREE) { console.warn("[Mascot] 未检测到 THREE，请先引入 three.min.js"); return; }

  /* 素材路径：由本脚本自身地址推导，组件跨域接入时也能取到 */
  var BASE = (function () {
    var s = document.currentScript ||
      (function () { var a = document.getElementsByTagName("script"); return a[a.length - 1]; })();
    if (s && s.src) return s.src.replace(/mascot\w*\.js.*$/, "");
    return "";
  })();
  /* 素材地址：默认取 static/mascot/ 下的 PNG；
     若页面先定义了 window.MASCOT_ASSETS（key = "student_front" / "teacher_avatar" 等，值为 URL 或 data: 串），
     则优先用它 —— 这样以 file:// 直接打开的页面也能用（本地图片进不了 WebGL） */
  function assetUrl(key) {
    var A = global.MASCOT_ASSETS;
    return (A && A[key]) || BASE + "mascot/" + key + ".png";
  }
  function imgUrl(role, view) { return assetUrl(role + "_" + view); }
  function avatarUrl(role) { return assetUrl(role + "_avatar"); }

  var VIEWS = ["front", "side", "back"];

  /* ---------------- 三端角色与专属动作 ---------------- */
  var ROLES = {
    teacher: { name: "教师端", outfit: "学院风小礼服", actions: ["lecture", "nod", "present", "bow"] },
    student: { name: "学生端", outfit: "卫衣 + 耳机", actions: ["wave", "cheer", "think", "groove"] },
    admin: { name: "管理端", outfit: "科技风发光外套", actions: ["scan", "approve", "alert", "dispatch"] }
  };

  /* 姿态字段：
     x/y 整体位移 · yaw 朝向（决定用哪个视角图）· glow/hex 背后光晕
     brot/bsx/bsy 身体（以脚底为支点）倾斜与挤压拉伸
     hrot/hy/hsx/hsy 头（以脖子为支点）歪头、点头与缩放 */
  var POSE0 = {
    x: 0, y: 0, yaw: 0, glow: 0.35, hex: 0x22d3ee,
    brot: 0, bsx: 1, bsy: 1, hrot: 0, hy: 0, hsx: 1, hsy: 1
  };

  function env(k) { return k < 0.15 ? k / 0.15 : (k > 0.85 ? (1 - k) / 0.15 : 1); }

  /* 动作表：dur 秒；fn(p, t, k, fx) 改写目标姿态 p（t 已过秒数，k 进度 0~1），
     fx 可在动作中生成特效（once / every 控制触发次数） */
  var ACTIONS = {
    /* ============ 教师端：讲课型，幅度克制 ============ */
    lecture: { label: "讲解", role: "teacher", dur: 3.8, fn: function (p, t, k, fx) {
      var e = env(k);
      p.brot = Math.sin(t * 2.2) * 0.03 * e;             // 身体轻摆
      p.hrot = Math.sin(t * 2.2 + 1.0) * 0.14 * e;       // 头跟着节奏点
      p.hy = Math.sin(t * 4.4) * 0.035 * e;
      p.yaw = Math.sin(t * 1.4) * 14 * e;
      if (fx.every("spark", 1.1, t)) fx.spawn("spark", { x: 1.15, y: 1.5, dur: 0.9, rise: 0.2, size: 0.5 });
      if (fx.once("ring")) fx.spawn("ring", { x: 0, y: -1.5, dur: 1.2, size: 1.5 });
    } },
    nod: { label: "点头认可", role: "teacher", dur: 2.6, fn: function (p, t, k, fx) {
      var e = env(k), n = Math.max(0, Math.sin(t * 7));
      p.hy = -0.16 * n * e;                              // 点头：头下沉
      p.hsy = 1 - 0.06 * n * e;
      p.bsy = 1 - 0.015 * n * e;
      if (k > 0.45 && fx.once("check")) fx.spawn("check", { x: 1.2, y: 1.45, dur: 1.3, rise: 0.15, size: 0.55 });
    } },
    present: { label: "摊手展示", role: "teacher", dur: 3.2, fn: function (p, t, k, fx) {
      var e = env(k);
      p.bsx = 1 + 0.05 * e; p.bsy = 1 + 0.03 * e;         // 整体放大，像展开双手
      p.hrot = -0.10 * e;                                // 头微仰
      p.hy = 0.05 * e;
      p.yaw = Math.sin(k * Math.PI * 2) * 26 * e;        // 左右示意
      if (fx.once("ring")) fx.spawn("ring", { x: 0, y: 0.2, dur: 1.4, size: 1.6 });
      if (fx.every("spark", 0.9, t)) {
        fx.spawn("spark", { x: (Math.floor(t / 0.9) % 2 ? 1 : -1) * 1.2, y: 1.1, dur: 0.9, rise: 0.25, size: 0.45 });
      }
    } },
    bow: { label: "致意鞠躬", role: "teacher", dur: 2.8, fn: function (p, t, k, fx) {
      var e = Math.sin(Math.PI * k);
      p.bsy = 1 - 0.13 * e;                              // 身体前倾
      p.y = -0.2 * e;
      p.brot = 0.04 * e;
      p.hy = -0.2 * e;                                   // 头低得更深
      p.hrot = 0.06 * e;
    } },

    /* ============ 学生端：活泼，跳跃、挥手、律动 ============ */
    wave: { label: "挥手问好", role: "student", dur: 2.8, fn: function (p, t, k, fx) {
      var e = env(k);
      p.brot = Math.sin(t * 8) * 0.07 * e;               // 身体左右摇
      p.hrot = -0.18 * e + Math.sin(t * 8) * 0.05 * e;   // 头歪向一侧
      p.y = Math.abs(Math.sin(t * 4)) * 0.1 * e;
      if (fx.once("hi")) fx.spawn("hi", { x: 1.3, y: 1.5, dur: 2.0, size: 0.8 });
      if (fx.every("spark", 0.7, t)) fx.spawn("spark", { x: -1.15, y: 1.15, dur: 0.8, rise: 0.2, size: 0.5 });
    } },
    cheer: { label: "欢呼跳起", role: "student", dur: 2.8, fn: function (p, t, k, fx) {
      var e = env(k), s = Math.abs(Math.sin(t * 7));
      p.y = 0.5 * s * e;                                 // 跳起
      p.bsy = 1 + (s - 0.4) * 0.1 * e;                   // 起跳拉长、落地压扁
      p.bsx = 1 - (s - 0.4) * 0.07 * e;
      p.hrot = Math.sin(t * 7) * 0.08 * e;
      p.hy = 0.06 * s * e;
      if (fx.every("spark", 0.35, t)) fx.spawn("spark", { x: Math.sin(t * 13) * 1.2, y: 1.6, dur: 0.9, rise: 0.35, size: 0.45 });
      if (fx.every("ring", 0.9, t)) fx.spawn("ring", { x: 0, y: -1.5, dur: 0.9, size: 1.3 });
    } },
    think: { label: "托腮思考", role: "student", dur: 3.6, fn: function (p, t, k, fx) {
      var e = env(k);
      p.hrot = -0.22 * e;                                // 歪头
      p.hy = 0.03 * e;
      p.yaw = -18 * e;
      p.brot = -0.02 * e;
      if (fx.once("q")) fx.spawn("question", { x: 1.2, y: 1.65, dur: 3.0, size: 0.7, rise: 0.1 });
      if (fx.once("dots")) fx.spawn("dots", { x: -1.15, y: 1.55, dur: 3.0, size: 0.75 });
    } },
    groove: { label: "戴耳机律动", role: "student", dur: 3.6, fn: function (p, t, k, fx) {
      var e = env(k), s = Math.sin(t * 5.2);
      p.brot = 0.07 * s * e;
      p.x = 0.08 * s * e;
      p.y = Math.abs(s) * 0.12 * e;
      p.hrot = -0.13 * s * e;                            // 头与身体反相
      p.hy = -0.05 * Math.abs(s) * e;
      if (fx.every("note", 0.6, t)) {
        fx.spawn("note", { x: (Math.floor(t / 0.6) % 2 ? 1.25 : -1.25), y: 1.25, dur: 1.4, rise: 0.6, size: 0.5, phase: t });
      }
    } },

    /* ============ 管理端：巡检型，扫描、审批、告警、调度 ============ */
    scan: { label: "巡检扫描", role: "admin", dur: 3.4, fn: function (p, t, k, fx) {
      var e = env(k);
      p.yaw = Math.sin(t * 2.3) * 78 * e;                // 左右扫视，侧面视角会被带出来
      p.glow = 0.5 + 0.35 * Math.abs(Math.sin(t * 5)) * e;
      if (fx.once("beam")) fx.spawn("beam", { x: 0, y: 0, dur: 3.2 });
    } },
    approve: { label: "审批通过", role: "admin", dur: 2.6, fn: function (p, t, k, fx) {
      var e = env(k);
      p.y = Math.abs(Math.sin(t * 5)) * 0.16 * e;
      p.bsy = 1 + 0.02 * e;
      p.hrot = -0.08 * e;
      p.hex = 0x34d399;                                  // 光晕转绿
      p.glow = 0.75 * e + 0.35;
      if (fx.once("check")) fx.spawn("check", { x: 1.2, y: 1.45, dur: 1.8, rise: 0.12, size: 0.6 });
    } },
    alert: { label: "异常告警", role: "admin", dur: 2.8, fn: function (p, t, k, fx) {
      var e = env(k);
      p.x = Math.sin(t * 32) * 0.08 * e;                 // 抖动
      p.bsy = 1 + 0.02 * e;
      p.hrot = Math.sin(t * 16) * 0.05 * e;
      p.hex = 0xef4444;                                  // 光晕转红
      p.glow = 0.85 * e + 0.35;
      if (fx.once("warn")) fx.spawn("warn", { x: 0, y: 1.95, dur: 2.6, size: 0.6 });
    } },
    dispatch: { label: "调度派发", role: "admin", dur: 3.6, fn: function (p, t, k, fx) {
      var e = k < 0.5 ? 2 * k * k : 1 - Math.pow(-2 * k + 2, 2) / 2;   // 缓入缓出
      p.yaw = 360 * e;                                   // 转身一整圈：正面 → 侧面 → 背面 → 侧面 → 正面
      p.brot = Math.sin(t * 2.6) * 0.03;
      p.glow = 0.5 + 0.3 * Math.abs(Math.sin(t * 5.2));
      if (fx.every("ring", 0.9, t)) fx.spawn("ring", { x: 0, y: -1.5, dur: 1.0, size: 1.4 });
    } },

    /* ============ 登录页：三个吉祥物各自的「欢迎使用本系统」 ============
       全部是招手式问候：始终正面（yaw=0），不转身、不切视角，三端只是性格不同 ——
       学生端 = 快速挥手 + 欢呼跳起；教师端 = 慢速挥手 + 点头致意；管理端 = 干练挥手 + 审批通过。
       头顶正上方弹出「欢迎使用」气泡（x=0，窄画布也放得下）。 */
    welcome_student: { label: "欢迎使用", role: "student", dur: 5.2, fn: function (p, t, k, fx) {
      p.yaw = 0;                                         // 始终正面
      if (t < 2.6) {                                     // 第一拍：快速挥手
        var e1 = env(t / 2.6), s1 = Math.sin(t * 8);
        p.brot = s1 * 0.07 * e1;                         // 身体左右摇
        p.x = s1 * 0.05 * e1;
        p.hrot = -0.18 * e1 + s1 * 0.05 * e1;            // 头歪向一侧跟着摇
        p.y = Math.abs(Math.sin(t * 4)) * 0.1 * e1;      // 小跳
      } else {                                           // 第二拍：欢呼跳起
        var t2 = t - 2.6, e2 = env(t2 / 2.6), s = Math.abs(Math.sin(t2 * 7));
        p.y = 0.5 * s * e2;
        p.bsy = 1 + (s - 0.4) * 0.1 * e2;
        p.bsx = 1 - (s - 0.4) * 0.07 * e2;
        p.hrot = Math.sin(t2 * 7) * 0.08 * e2;
        p.hy = 0.06 * s * e2;
        if (fx.every("ring", 0.9, t2)) fx.spawn("ring", { x: 0, y: -1.5, dur: 0.9, size: 1.3 });
      }
      if (fx.once("hi")) fx.spawn("hi", { x: 0, y: 2.05, dur: 2.5, size: 0.62, text: "欢迎使用" });   // 跳起前收掉，避免挡住头
      if (fx.every("spark", 0.6, t)) {
        fx.spawn("spark", { x: Math.sin(t * 7) * 1.2, y: 1.3, dur: 0.9, rise: 0.25, size: 0.45 });
      }
    } },
    welcome_teacher: { label: "欢迎使用", role: "teacher", dur: 5.6, fn: function (p, t, k, fx) {
      p.yaw = 0;                                         // 始终正面
      if (t < 2.8) {                                     // 第一拍：慢速挥手
        var e1 = env(t / 2.8), s1 = Math.sin(t * 4.6);
        p.brot = s1 * 0.045 * e1;                        // 幅度比学生端小、节奏更慢
        p.x = s1 * 0.04 * e1;
        p.hrot = -0.12 * e1 + s1 * 0.04 * e1;
        p.y = Math.abs(Math.sin(t * 2.3)) * 0.05 * e1;
        if (fx.once("ring")) fx.spawn("ring", { x: 0, y: -1.5, dur: 1.4, size: 1.5 });
      } else {                                           // 第二拍：点头致意
        var e2 = Math.sin(Math.PI * Math.min(1, (t - 2.8) / 2.8));
        p.bsy = 1 - 0.13 * e2;
        p.y = -0.2 * e2;
        p.brot = 0.04 * e2;
        p.hy = -0.2 * e2;
        p.hrot = 0.06 * e2;
      }
      if (fx.once("hi")) fx.spawn("hi", { x: 0, y: 2.05, dur: 3.8, size: 0.62, text: "欢迎使用" });
      if (fx.every("spark", 0.9, t)) {
        fx.spawn("spark", { x: (Math.floor(t / 0.9) % 2 ? 1 : -1) * 1.2, y: 1.1, dur: 0.9, rise: 0.25, size: 0.45 });
      }
    } },
    welcome_admin: { label: "欢迎使用", role: "admin", dur: 5.8, fn: function (p, t, k, fx) {
      p.yaw = 0;                                         // 始终正面
      if (t < 2.9) {                                     // 第一拍：干练挥手
        var e1 = env(t / 2.9), s1 = Math.sin(t * 6.2);
        p.brot = s1 * 0.05 * e1;
        p.x = s1 * 0.04 * e1;
        p.hrot = -0.14 * e1 + s1 * 0.04 * e1;
        p.y = Math.abs(Math.sin(t * 3.1)) * 0.07 * e1;
        p.glow = 0.5 + 0.3 * Math.abs(Math.sin(t * 5)) * e1;   // 光晕随挥手闪动
        if (fx.once("ring")) fx.spawn("ring", { x: 0, y: -1.5, dur: 1.2, size: 1.5 });
      } else {                                           // 第二拍：审批通过（对勾 + 绿光）
        var t2 = t - 2.9, e2 = env(t2 / 2.9);
        p.y = Math.abs(Math.sin(t2 * 5)) * 0.16 * e2;
        p.bsy = 1 + 0.02 * e2;
        p.hrot = -0.08 * e2;
        p.hex = 0x34d399;                                // 光晕转绿
        p.glow = 0.75 * e2 + 0.35;
        if (fx.once("check")) fx.spawn("check", { x: 1.2, y: 1.45, dur: 1.8, rise: 0.12, size: 0.6 });
      }
      if (fx.once("hi")) fx.spawn("hi", { x: 0, y: 2.05, dur: 2.8, size: 0.62, text: "欢迎使用" });   // 第二拍小跳前收掉
      if (fx.every("spark", 0.8, t)) {
        fx.spawn("spark", { x: (Math.floor(t / 0.8) % 2 ? -1 : 1) * 1.2, y: 1.2, dur: 0.9, rise: 0.25, size: 0.45 });
      }
    } }
  };

  var MOOD_HEX = { idle: 0x22d3ee, thinking: 0xf59e0b, happy: 0x34d399, error: 0xef4444 };

  /* ---------------- 素材加载（全局缓存，多实例共享） ---------------- */
  var imgCache = {}, imgObj = {}, layerCache = {}, avatarReady = {}, preloadPromise = null;

  function isCrossOrigin(url) {
    return /^https?:\/\//i.test(url) && url.indexOf(location.origin) !== 0;
  }

  function loadImage(url) {
    if (imgCache[url]) return imgCache[url];
    imgCache[url] = new Promise(function (resolve, reject) {
      var im = new Image();
      if (isCrossOrigin(url)) im.crossOrigin = "anonymous";   // 跨域素材必须走 CORS 才能进 WebGL
      im.onload = function () { imgObj[url] = im; resolve(im); };
      im.onerror = function () {
        if (im.crossOrigin) {            // 服务端未放行 CORS：退回普通加载（仅 <img> 可显示）
          var im2 = new Image();
          im2.onload = function () { im2.tainted = true; imgObj[url] = im2; resolve(im2); };
          im2.onerror = function () { reject(new Error("素材加载失败：" + url)); };
          im2.src = url;
          return;
        }
        reject(new Error("素材加载失败：" + url));
      };
      im.src = url;
    });
    return imgCache[url];
  }

  function preload() {
    if (!preloadPromise) {
      var urls = [];
      Object.keys(ROLES).forEach(function (r) {
        VIEWS.forEach(function (v) { urls.push(loadImage(imgUrl(r, v))); });
        urls.push(loadImage(avatarUrl(r)));
      });
      preloadPromise = Promise.all(urls).catch(function () { /* 忽略单张失败 */ });
    }
    return preloadPromise;
  }

  /* 静态头像：把预生成的头像 PNG 画到 2D 画布，返回 dataURL（未加载完成返回 ""） */
  Object.keys(ROLES).forEach(function (r) {
    loadImage(avatarUrl(r)).then(function () { avatarReady[r] = true; }).catch(function () {});
  });
  function avatar(role) {
    var im = imgObj[avatarUrl(role)];
    if (!im) return "";
    var size = 128, c = document.createElement("canvas");
    c.width = c.height = size;
    try {
      c.getContext("2d").drawImage(im, 0, 0, size, size);
      return c.toDataURL("image/png");
    } catch (e) {
      return "";                        // 画布被跨域污染：交由调用方退回图片 URL
    }
  }

  /* ---------------- 分层：把素材按脖子切成「头 / 身体」两层 ---------------- */
  function findNeck(im, W, H) {
    /* 脖子 = 头部以下、身体以上最窄的一行（0.36H ~ 0.60H 之间取不透明宽度最小处） */
    try {
      var c = document.createElement("canvas");
      c.width = W; c.height = H;
      var ctx = c.getContext("2d", { willReadFrequently: true });
      ctx.drawImage(im, 0, 0);
      var d = ctx.getImageData(0, 0, W, H).data;
      var best = -1, bestW = 1e9, bestX = W / 2;
      for (var y = Math.floor(H * 0.36); y < Math.floor(H * 0.60); y++) {
        var a = -1, b = -1, row = y * W * 4;
        for (var x = 0; x < W; x++) {
          if (d[row + x * 4 + 3] > 128) { if (a < 0) a = x; b = x; }
        }
        if (a < 0) continue;
        var w = b - a + 1;
        if (w < bestW) { bestW = w; best = y; bestX = (a + b) / 2; }
      }
      return best > 0 ? { y: best, x: bestX } : null;
    } catch (e) {
      return null;                      // 跨域污染无法读像素：退回经验比例
    }
  }

  function splitImage(im) {
    var W = im.naturalWidth, H = im.naturalHeight;
    var neck = findNeck(im, W, H) || { y: Math.round(H * 0.46), x: W / 2 };
    var over = Math.max(24, Math.round(H * 0.03));        // 身体层向上多带一段，歪头时不露缝
    var bodyTop = Math.max(0, neck.y - over);
    var head = document.createElement("canvas");
    head.width = W; head.height = neck.y;
    head.getContext("2d").drawImage(im, 0, 0, W, neck.y, 0, 0, W, neck.y);
    var body = document.createElement("canvas");
    body.width = W; body.height = H - bodyTop;
    var bg = body.getContext("2d");
    bg.drawImage(im, 0, bodyTop, W, H - bodyTop, 0, 0, W, H - bodyTop);
    /* 多带的那段做渐隐：静止时完全被头盖住，歪头露出时是柔和过渡而不是硬边 */
    bg.globalCompositeOperation = "destination-out";
    var fade = bg.createLinearGradient(0, 0, 0, over);
    fade.addColorStop(0, "rgba(0,0,0,1)");
    fade.addColorStop(1, "rgba(0,0,0,0)");
    bg.fillStyle = fade;
    bg.fillRect(0, 0, W, over);
    bg.globalCompositeOperation = "source-over";
    return { head: head, body: body, meta: { W: W, H: H, neckY: neck.y, neckX: neck.x, bodyTop: bodyTop } };
  }

  function layers(role, view) {
    var key = role + "_" + view;
    if (layerCache[key]) return layerCache[key];
    var L = layerCache[key] = {
      head: new THREE.Texture(), body: new THREE.Texture(), meta: null, ready: false, promise: null
    };
    L.head.encoding = THREE.sRGBEncoding;
    L.body.encoding = THREE.sRGBEncoding;
    L.promise = loadImage(imgUrl(role, view)).then(function (im) {
      if (im.tainted) return;           // 跨域且无 CORS：WebGL 不可用，保持空白
      var s = splitImage(im);
      L.head.image = s.head; L.head.needsUpdate = true;
      L.body.image = s.body; L.body.needsUpdate = true;
      L.meta = s.meta; L.ready = true;
    }).catch(function () { /* 缺图时保持空白，不阻断渲染 */ });
    return L;
  }

  /* 预先生成某角色三个视角的分层贴图，切换视角/角色时不再出现空白帧 */
  function prepare(role) {
    return Promise.all(VIEWS.map(function (v) { return layers(role, v).promise; }));
  }

  /* ---------------- 特效贴图（canvas 现画，不依赖字体文件） ---------------- */
  function circle(g, x, y, r) { g.beginPath(); g.arc(x, y, r, 0, Math.PI * 2); }
  function roundRect(g, x, y, w, h, r) {
    g.beginPath();
    g.moveTo(x + r, y); g.lineTo(x + w - r, y); g.quadraticCurveTo(x + w, y, x + w, y + r);
    g.lineTo(x + w, y + h - r); g.quadraticCurveTo(x + w, y + h, x + w - r, y + h);
    g.lineTo(x + r, y + h); g.quadraticCurveTo(x, y + h, x, y + h - r);
    g.lineTo(x, y + r); g.quadraticCurveTo(x, y, x + r, y); g.closePath();
  }
  function star4(g, cx, cy, outer, inner) {
    g.beginPath();
    for (var i = 0; i < 8; i++) {
      var r = i % 2 ? inner : outer, a = i * Math.PI / 4 - Math.PI / 2;
      g[i ? "lineTo" : "moveTo"](cx + Math.cos(a) * r, cy + Math.sin(a) * r);
    }
    g.closePath();
  }

  var fxTex = {};
  function fxTexture(kind, text) {
    var key = text ? kind + ":" + text : kind;      // 带文字的气泡按文字分别缓存
    if (fxTex[key]) return fxTex[key];
    var c = document.createElement("canvas"), S = 128, g;
    c.width = c.height = S;
    g = c.getContext("2d");
    if (kind === "spark") {
      var grd = g.createRadialGradient(64, 64, 2, 64, 64, 62);
      grd.addColorStop(0, "rgba(255,255,255,1)");
      grd.addColorStop(0.3, "rgba(255,236,170,0.95)");
      grd.addColorStop(1, "rgba(255,200,80,0)");
      g.fillStyle = grd; star4(g, 64, 64, 60, 15); g.fill();
    } else if (kind === "check") {
      g.fillStyle = "#10b981"; circle(g, 64, 64, 56); g.fill();
      g.strokeStyle = "#ffffff"; g.lineWidth = 15; g.lineCap = "round"; g.lineJoin = "round";
      g.beginPath(); g.moveTo(36, 66); g.lineTo(56, 86); g.lineTo(94, 44); g.stroke();
    } else if (kind === "warn") {
      g.fillStyle = "#ef4444"; g.strokeStyle = "#ffffff"; g.lineWidth = 7; g.lineJoin = "round";
      g.beginPath(); g.moveTo(64, 12); g.lineTo(118, 112); g.lineTo(10, 112); g.closePath();
      g.fill(); g.stroke();
      g.fillStyle = "#ffffff"; g.fillRect(57, 42, 14, 38); circle(g, 64, 96, 8); g.fill();
    } else if (kind === "question") {
      g.font = "bold 104px sans-serif"; g.textAlign = "center"; g.textBaseline = "middle";
      g.lineWidth = 13; g.strokeStyle = "rgba(8,12,28,0.92)"; g.strokeText("?", 64, 70);
      g.fillStyle = "#fbbf24"; g.fillText("?", 64, 70);
    } else if (kind === "note") {
      g.font = "bold 96px sans-serif"; g.textAlign = "center"; g.textBaseline = "middle";
      g.lineWidth = 11; g.strokeStyle = "rgba(8,12,28,0.92)"; g.strokeText("♪", 64, 70);
      g.fillStyle = "#67e8f9"; g.fillText("♪", 64, 70);
    } else if (kind === "dots") {
      g.fillStyle = "#fbbf24";
      [34, 64, 94].forEach(function (x) { circle(g, x, 64, 11); g.fill(); });
    } else if (kind === "ring") {
      g.strokeStyle = "rgba(103,232,249,0.95)"; g.lineWidth = 8;
      g.beginPath(); g.ellipse(64, 64, 56, 20, 0, 0, Math.PI * 2); g.stroke();
    } else if (kind === "hi") {
      var label = text || "嗨~";
      c.width = 224; c.height = 128;                 // 气泡按文字加宽
      g = c.getContext("2d");
      g.fillStyle = "#ffffff"; roundRect(g, 8, 18, 208, 76, 26); g.fill();
      g.beginPath(); g.moveTo(96, 92); g.lineTo(84, 122); g.lineTo(124, 92); g.closePath(); g.fill();
      g.fillStyle = "#1e293b"; g.font = "bold 40px sans-serif";
      g.textAlign = "center"; g.textBaseline = "middle"; g.fillText(label, 112, 58);
    } else if (kind === "beam") {
      c.width = 512; c.height = 48;
      g = c.getContext("2d");
      var lg = g.createLinearGradient(0, 0, 0, 48);
      lg.addColorStop(0, "rgba(34,211,238,0)");
      lg.addColorStop(0.45, "rgba(34,211,238,0.55)");
      lg.addColorStop(0.5, "rgba(224,252,255,1)");
      lg.addColorStop(0.55, "rgba(34,211,238,0.55)");
      lg.addColorStop(1, "rgba(34,211,238,0)");
      g.fillStyle = lg; g.fillRect(0, 0, 512, 48);
      var hg = g.createLinearGradient(0, 0, 512, 0);
      hg.addColorStop(0, "rgba(0,0,0,1)"); hg.addColorStop(0.12, "rgba(0,0,0,0)");
      hg.addColorStop(0.88, "rgba(0,0,0,0)"); hg.addColorStop(1, "rgba(0,0,0,1)");
      g.globalCompositeOperation = "destination-out";
      g.fillStyle = hg; g.fillRect(0, 0, 512, 48);
    }
    var tex = new THREE.CanvasTexture(c);
    tex.encoding = THREE.sRGBEncoding;
    tex.userData = { aspect: c.width / c.height };   // 贴图宽高比，气泡类特效按它拉伸
    fxTex[key] = tex;
    return tex;
  }

  /* ============================================================
     create：构建一个吉祥物实例（独立场景 + 渲染器）
     opts: { canvas, role, view:'full'|'bust', halo, stars }
     ============================================================ */
  function create(opts) {
    opts = opts || {};
    var canvas = opts.canvas;
    if (!canvas) throw new Error("Mascot.create 需要 canvas");
    var view = opts.view === "bust" ? "bust" : "full";
    var zoom = opts.zoom > 0 ? opts.zoom : 1;        // >1 把相机拉远，给特效留出空间

    var renderer = new THREE.WebGLRenderer({ canvas: canvas, antialias: true, alpha: true });
    renderer.setPixelRatio(Math.min(global.devicePixelRatio || 1, 2));
    renderer.outputEncoding = THREE.sRGBEncoding;
    var scene = new THREE.Scene();
    var camera = new THREE.PerspectiveCamera(view === "bust" ? 30 : 36, 1, 0.1, 100);
    var camBase = view === "bust" ? [0, 0, 4.3 * zoom] : [0, -0.35, 7.2 * zoom];
    var lookBase = view === "bust" ? [0, 0, 0] : [0, -0.35, 0];
    camera.position.set(camBase[0], camBase[1], camBase[2]);
    camera.lookAt(lookBase[0], lookBase[1], lookBase[2]);

    /* 角色：root（整体位移）→ bodyG（脚底支点）→ 身体平面 + headG（脖子支点）→ 头平面 */
    var PLANE = new THREE.PlaneGeometry(1, 1);
    var root = new THREE.Group(), bodyG = new THREE.Group(), headG = new THREE.Group();
    var bodyMat = new THREE.MeshBasicMaterial({ transparent: true, depthWrite: false, side: THREE.DoubleSide });
    var headMat = new THREE.MeshBasicMaterial({ transparent: true, depthWrite: false, side: THREE.DoubleSide });
    var bodyPlane = new THREE.Mesh(PLANE, bodyMat), headPlane = new THREE.Mesh(PLANE, headMat);
    bodyPlane.renderOrder = 1; headPlane.renderOrder = 2;
    bodyG.add(bodyPlane); headG.add(headPlane); bodyG.add(headG); root.add(bodyG);
    root.visible = false;
    scene.add(root);

    /* 背后光晕（径向渐变贴图，颜色随情绪/动作变化） */
    var gc = document.createElement("canvas"); gc.width = gc.height = 256;
    var g2 = gc.getContext("2d");
    var grad = g2.createRadialGradient(128, 128, 8, 128, 128, 128);
    /* 渐变做得比较"平"：角色轮廓之外仍保留足够亮度，光晕颜色（青/琥珀/绿/红）才看得出来 */
    grad.addColorStop(0, "rgba(255,255,255,0.95)");
    grad.addColorStop(0.5, "rgba(255,255,255,0.75)");
    grad.addColorStop(0.8, "rgba(255,255,255,0.35)");
    grad.addColorStop(1, "rgba(255,255,255,0)");
    g2.fillStyle = grad; g2.fillRect(0, 0, 256, 256);
    var glowTex = new THREE.CanvasTexture(gc);
    var glowMat = new THREE.MeshBasicMaterial({
      map: glowTex, transparent: true, depthWrite: false, blending: THREE.AdditiveBlending, opacity: 0.35
    });
    var glowMesh = new THREE.Mesh(PLANE, glowMat);
    glowMesh.position.z = -0.2; glowMesh.renderOrder = 0;
    scene.add(glowMesh);

    /* 可选：底座光环 / 粒子星空 */
    var halo = null, halo2 = null, stars = null;
    if (opts.halo) {
      halo = new THREE.Mesh(new THREE.TorusGeometry(1.05, 0.05, 10, 60),
        new THREE.MeshBasicMaterial({ color: 0x22d3ee, transparent: true, opacity: 0.7 }));
      halo.rotation.x = Math.PI / 2; halo.position.y = -1.8; scene.add(halo);
      halo2 = new THREE.Mesh(new THREE.TorusGeometry(1.35, 0.025, 10, 60),
        new THREE.MeshBasicMaterial({ color: 0x6366f1, transparent: true, opacity: 0.4 }));
      halo2.rotation.x = Math.PI / 2; halo2.position.y = -1.8; scene.add(halo2);
    }
    if (opts.stars) {
      var sg = new THREE.BufferGeometry(), pts = new Float32Array(240 * 3);
      for (var i = 0; i < pts.length; i++) pts[i] = (Math.random() - 0.5) * 24;
      sg.setAttribute("position", new THREE.BufferAttribute(pts, 3));
      stars = new THREE.Points(sg, new THREE.PointsMaterial(
        { color: 0x8899ff, size: 0.045, transparent: true, opacity: 0.7 }));
      scene.add(stars);
    }

    /* ---------------- 布局：按素材比例与脖子位置摆放两层 ---------------- */
    var baseH = 3.3, role = opts.role || "student", lay = null;
    function layout(curView) {
      var L = layers(role, curView);
      if (!L.ready) { root.visible = false; lay = null; return; }
      root.visible = true;
      var m = L.meta;
      var k = view === "bust" ? 1.15 : 1;
      var h = baseH * k, w = h * (m.W / m.H);
      var yc = view === "bust" ? -0.726 * k : 0;
      var top = yc + h / 2, bot = yc - h / 2;
      var py = top - (m.neckY / m.H) * h;                 // 脖子 y
      var px = (m.neckX / m.W - 0.5) * w;                 // 脖子 x
      var bTop = top - (m.bodyTop / m.H) * h;             // 身体层顶边
      bodyPlane.scale.set(w, bTop - bot, 1);
      bodyPlane.position.set(0, (bTop + bot) / 2 - bot, 0);
      bodyG.position.set(0, bot, 0);                      // 脚底支点
      headG.position.set(px, py - bot, 0);                // 脖子支点（相对身体组）
      headPlane.matrixAutoUpdate = false;                 // 头平面用「剪切」矩阵：底边（脖子）不动，只有头顶偏移
      bodyMat.map = L.body; headMat.map = L.head;
      lay = {
        w: w, h: h, yc: yc, top: top, bot: bot, py: py, px: px,
        headW: w, headH: top - py, headCx: -px, headCy: (top - py) / 2
      };
    }

    /* ---------------- 特效管理 ---------------- */
    var fxItems = [], scopes = { act: {}, mood: {} };
    function fxScope(name) {
      return {
        once: function (key) {
          if (scopes[name][key]) return false;
          scopes[name][key] = true; return true;
        },
        every: function (key, period, t) {
          var n = Math.floor(t / period);
          if (scopes[name][key] === n) return false;
          scopes[name][key] = n; return true;
        },
        spawn: function (kind, o) {
          var mat = new THREE.MeshBasicMaterial({
            map: fxTexture(kind, o.text), transparent: true, depthWrite: false, depthTest: false,
            blending: kind === "beam" || kind === "spark" || kind === "ring"
              ? THREE.AdditiveBlending : THREE.NormalBlending
          });
          var mesh = new THREE.Mesh(PLANE, mat);
          mesh.renderOrder = 10;
          scene.add(mesh);
          fxItems.push({ mesh: mesh, kind: kind, t: 0, dur: o.dur || 1, o: o });
        }
      };
    }
    function applyFx(it, k) {
      var o = it.o, m = it.mesh;
      var ks = lay.h / 3.3;                       // 特效坐标以全身视图为基准，半身视图按比例缩放
      var s = (o.size || 0.5) * ks;
      var asp = (m.material.map && m.material.map.userData && m.material.map.userData.aspect) || 1;
      var vh = Math.tan(camera.fov * Math.PI / 360) * camera.position.z;   // 可视半高
      var yMax = camera.position.y + vh, yMin = camera.position.y - vh;
      var x = cur.x + (o.x || 0) * ks, y = lay.yc + cur.y + (o.y || 0) * ks;
      var a = 1, sc = 1, rot = 0, dy = 0;
      switch (it.kind) {
        case "spark":
          sc = 0.3 + 0.9 * Math.sin(Math.PI * Math.min(1, k * 1.6));
          a = k < 0.7 ? 1 : (1 - k) / 0.3;
          rot = k * 1.4; dy = (o.rise || 0) * k;
          break;
        case "check":
          sc = k < 0.25 ? 0.4 + 0.8 * (k / 0.25) : 1 + 0.08 * Math.sin((k - 0.25) * 9);
          a = k > 0.75 ? (1 - k) / 0.25 : 1;
          dy = (o.rise || 0) * k;
          break;
        case "warn":
          a = 0.55 + 0.45 * Math.sin(k * 26);
          sc = 1 + 0.06 * Math.sin(k * 26);
          x += Math.sin(k * 40) * 0.04;
          break;
        case "question":
          sc = k < 0.2 ? k / 0.2 : 1;
          dy = Math.sin(k * 7) * 0.08 + (o.rise || 0) * k;
          a = k > 0.8 ? (1 - k) / 0.2 : 1;
          rot = Math.sin(k * 5) * 0.12;
          break;
        case "note":
          dy = (o.rise || 0.5) * k;
          x += Math.sin(k * 6 + (o.phase || 0)) * 0.14;
          rot = Math.sin(k * 6) * 0.25;
          a = k < 0.15 ? k / 0.15 : (k > 0.7 ? (1 - k) / 0.3 : 1);
          break;
        case "dots":
          a = 0.35 + 0.65 * Math.abs(Math.sin(k * 9));
          break;
        case "ring":
          sc = 0.35 + k; a = 1 - k;
          break;
        case "hi":
          sc = k < 0.18 ? 0.5 + 0.6 * (k / 0.18) : 1;
          a = k > 0.8 ? (1 - k) / 0.2 : 1;
          dy = Math.sin(k * 8) * 0.05;
          break;
        case "beam":
          var b = Math.max(lay.bot, yMin + 0.1);                      // 半身视图里只扫到可视底边
          dy = (lay.top - (lay.top - b) * ((k * 2) % 1)) - y;         // 从头顶扫到脚底，共两遍
          a = 0.9;
          break;
      }
      if (it.kind !== "beam") {            // 特效整体留在可视范围内（半身视图头顶上方会被裁掉）
        var half = s * 0.5, halfX = half * asp, vw = vh * camera.aspect;
        if (y + dy + half > yMax) dy -= (y + dy + half) - (yMax - 0.04);
        if (y + dy - half < yMin) dy += (yMin + 0.04) - (y + dy - half);
        if (x + halfX > vw) x -= (x + halfX) - (vw - 0.04);
        if (x - halfX < -vw) x += (-vw + 0.04) - (x - halfX);
      }
      m.position.set(x, y + dy, 0.3);
      if (it.kind === "beam") m.scale.set(lay.w * 1.3, 0.18 * ks, 1);
      else m.scale.set(s * sc * asp, s * sc, 1);
      m.rotation.z = rot;
      m.material.opacity = Math.max(0, Math.min(1, a));
    }
    function updateFx(dt) {
      for (var i = fxItems.length - 1; i >= 0; i--) {
        var it = fxItems[i];
        if (!lay) continue;                 // 素材还没就绪：先留着，等布局可用再推进，避免特效被误删
        it.t += dt;
        var k = it.t / it.dur;
        if (k >= 1) {
          scene.remove(it.mesh); it.mesh.material.dispose(); fxItems.splice(i, 1);
          continue;
        }
        applyFx(it, k);
      }
    }
    function clearFx() {
      fxItems.forEach(function (it) { scene.remove(it.mesh); it.mesh.material.dispose(); });
      fxItems = [];
    }

    /* ================= 姿态与动作 ================= */
    var cur = Object.assign({}, POSE0), tgt = Object.assign({}, POSE0);
    var T = 0, mood = "idle", act = null;
    var curView = "front", turnT = 0, lastMood = "idle";
    var tmpCol = new THREE.Color();

    function moodPose(p, m, t, fx) {
      p.y = Math.sin(t * 1.6) * 0.07;                 // 悬浮
      p.bsy = 1 + Math.sin(t * 1.6) * 0.012;          // 呼吸
      p.yaw = Math.sin(t * 0.5) * 10;                 // 轻微左右转向
      p.hrot = Math.sin(t * 0.9) * 0.05;              // 头微微晃
      p.glow = 0.32 + Math.sin(t * 2) * 0.06;
      p.hex = MOOD_HEX.idle;
      if (m === "thinking") {
        p.yaw = Math.sin(t * 1.3) * 26;
        p.hrot = 0.09 + Math.sin(t * 1.1) * 0.03;
        p.glow = 0.5 + Math.sin(t * 6) * 0.15;
        p.hex = MOOD_HEX.thinking;
        if (fx.every("dots", 1.6, t)) fx.spawn("dots", { x: 1.15, y: 1.6, dur: 1.4, size: 0.65 });
      } else if (m === "happy") {
        p.y = Math.abs(Math.sin(t * 6)) * 0.2;
        p.bsy = 1 + Math.abs(Math.sin(t * 6)) * 0.03;
        p.hrot = Math.sin(t * 6) * 0.06;
        p.glow = 0.6; p.hex = MOOD_HEX.happy;
        if (fx.every("spark", 0.5, t)) fx.spawn("spark", { x: Math.sin(t * 9) * 1.2, y: 1.6, dur: 0.9, rise: 0.3, size: 0.45 });
      } else if (m === "error") {
        p.x = Math.sin(t * 30) * 0.07;
        p.hrot = Math.sin(t * 20) * 0.05;
        p.glow = 0.8; p.hex = MOOD_HEX.error;
        if (fx.every("warn", 1.4, t)) fx.spawn("warn", { x: 0, y: 1.95, dur: 1.2, size: 0.55 });
      }
    }

    function normYaw(yaw) {
      var y = ((yaw % 360) + 360) % 360;
      return y > 180 ? y - 360 : y;
    }
    function pickView(yaw) {
      var a = Math.abs(normYaw(yaw));
      if (a <= 35) return "front";
      if (a <= 145) return "side";
      return "back";
    }

    function tick(dt) {
      T += dt;
      if (mood !== lastMood) { scopes.mood = {}; lastMood = mood; }
      var p = tgt, key;
      for (key in POSE0) p[key] = POSE0[key];
      moodPose(p, mood, T, fxScope("mood"));
      if (act) {
        act.t += dt;
        var k = act.t / act.dur;
        if (k >= 1) {
          if (act.loop) {                                // 循环播放：回到起点，特效的「只出一次」标记也一并复位
            act.t = 0; k = 0; scopes.act = {};
            act.fn(p, 0, 0, fxScope("act"));
          } else act = null;
        } else act.fn(p, act.t, k, fxScope("act"));
      }
      var a = 1 - Math.exp(-dt * 12);
      for (key in POSE0) cur[key] += (p[key] - cur[key]) * a;
      cur.hex = p.hex;                                 // 颜色直接切换，不插值

      var v = pickView(cur.yaw);
      if (v !== curView) { curView = v; turnT = 0.18; }
      turnT = Math.max(0, turnT - dt);
      var turn = turnT > 0 ? 0.8 + 0.2 * (1 - turnT / 0.18) : 1;   // 换视角时横向收一下，弱化跳变

      layout(curView);
      if (lay) {
        /* 侧面素材本身朝左：yaw>0（转向观众右侧）时水平翻转 */
        root.position.set(cur.x, cur.y, 0);
        root.scale.set((normYaw(cur.yaw) > 0 && curView === "side" ? -1 : 1) * turn, 1, 1);
        bodyG.rotation.z = cur.brot;
        bodyG.scale.set(cur.bsx, cur.bsy, 1);
        headG.position.y = (lay.py - lay.bot) + cur.hy;
        /* 头只继承身体一半的挤压，避免整体变形时头被拉得太多 */
        headG.scale.set(cur.hsx / Math.sqrt(cur.bsx), cur.hsy / Math.sqrt(cur.bsy), 1);
        /* 歪头用剪切实现：脖子那条边原地不动，只有头顶左右偏移，所以头和身体之间不会露缝 */
        var shx = -Math.tan(cur.hrot);
        headPlane.matrix.set(
          lay.headW, shx * lay.headH, 0, lay.headCx + shx * lay.headCy,
          0, lay.headH, 0, lay.headCy,
          0, 0, 1, 0,
          0, 0, 0, 1
        );
        headPlane.matrixWorldNeedsUpdate = true;
        glowMesh.position.set(cur.x, lay.yc + cur.y, -0.2);
        glowMesh.scale.set(lay.w * 2.1, lay.h * 1.4, 1);
        tmpCol.setHex(cur.hex);
        glowMat.color.copy(tmpCol);
        glowMat.opacity = Math.max(0, Math.min(1, cur.glow));
      }
      updateFx(dt);

      if (halo) {
        halo.rotation.z += dt * 0.6; halo2.rotation.z -= dt * 0.35;
        halo.material.opacity = 0.55 + Math.sin(T * 2) * 0.2;
      }
      if (stars) stars.rotation.y += dt * 0.02;
    }

    /* ================= 对外接口 ================= */
    function setRole(r) {
      if (!ROLES[r]) return false;
      role = r;
      if (act && ACTIONS[act.name] && ACTIONS[act.name].role !== r) act = null;
      clearFx();
      return true;
    }
    function play(name, opts) {
      var a = ACTIONS[name];
      if (!a) return false;
      act = { name: name, t: 0, dur: a.dur, fn: a.fn, loop: !!(opts && opts.loop) };   // loop:true 播完自动从头再来
      scopes.act = {};
      return true;
    }
    function setMood(m) { if (MOOD_HEX[m]) mood = m; }
    function actionsFor(r) {
      return ROLES[r || role].actions.map(function (id) {
        return { id: id, label: ACTIONS[id].label };
      });
    }

    var lastW = 0, lastH = 0;
    function resize() {
      var w = canvas.clientWidth || canvas.width || 300;
      var h = canvas.clientHeight || canvas.height || 300;
      if (w === lastW && h === lastH) return;
      lastW = w; lastH = h;
      renderer.setSize(w, h, false);
      camera.aspect = w / h; camera.updateProjectionMatrix();
      if (view === "bust") {              // 窄画布时把相机拉远，保证头部完整入镜
        camera.position.z = camBase[2] / Math.min(1, w / h);
      }
    }

    var running = false, last = 0, raf = 0;
    function loop(now) {
      if (!running) return;
      raf = global.requestAnimationFrame(loop);
      var dt = Math.min((now - last) / 1000, 0.05); last = now;
      resize(); tick(dt); renderer.render(scene, camera);
    }
    function start() {
      if (running) return;
      running = true; last = global.performance.now();
      raf = global.requestAnimationFrame(loop);
    }
    function stop() { running = false; global.cancelAnimationFrame(raf); }

    function snapshot() {
      resize(); tick(0.016); renderer.render(scene, camera);
      try { return canvas.toDataURL("image/png"); } catch (e) { return ""; }
    }

    function setLook(px, py) {
      camera.position.x = camBase[0] + px * 1.2;
      camera.position.y = camBase[1] - py * 0.8;
      camera.lookAt(lookBase[0], lookBase[1], lookBase[2]);
    }

    function dispose() {
      stop();
      clearFx();
      scene.traverse(function (o) {
        if (o.geometry) o.geometry.dispose();
        if (o.material && o.material.dispose) o.material.dispose();
      });
      glowTex.dispose();
      renderer.dispose();
    }

    preload();
    tick(0.016);

    return {
      scene: scene, camera: camera, renderer: renderer,
      setRole: setRole, play: play, setMood: setMood, mood: function () { return mood; },
      currentAction: function () { return act ? act.name : ""; },
      actionsFor: actionsFor, role: function () { return role; },
      start: start, stop: stop, tick: tick, resize: resize,
      snapshot: snapshot, setLook: setLook, dispose: dispose
    };
  }

  global.Mascot = {
    create: create, preload: preload, prepare: prepare, avatar: avatar,
    ROLES: ROLES, ACTIONS: ACTIONS
  };
})(window);
