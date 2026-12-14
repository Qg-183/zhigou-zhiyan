/* ============================================================
   mascot.js —— 系统吉祥物「知麟」3D 版（真实三维网格 + 蒙皮动作）
   - 模型由 tools/build_model3d.py 从三视图（正/侧/背）重建：
     正面图定轮廓、侧面图定厚度、距离场圆化成闭合曲面，与设计图 1:1 一致
   - 三向投影贴图：片元按静止姿态法线在 正/侧/背 三张原图之间加权取色，
     颜色原样输出（不做色彩空间换算），正面看过去与设计图逐像素一致
   - 线性蒙皮：身体 / 头 / 左臂（上臂+前臂）/ 右臂（上臂+前臂），动作是真实三维旋转
   - 没有任何光晕、底座光环与光束；特效只保留文字气泡与几个小图标
   依赖：three.min.js（需先引入）
   暴露：window.Mascot = { create(opts), preload(), prepare(role), avatar(role), ROLES, ACTIONS }
   ============================================================ */
(function (global) {
  "use strict";
  var THREE = global.THREE;
  if (!THREE) { console.warn("[Mascot] 未检测到 THREE，请先引入 three.min.js"); return; }

  var BASE = (function () {
    var s = document.currentScript ||
      (function () { var a = document.getElementsByTagName("script"); return a[a.length - 1]; })();
    if (s && s.src) return s.src.replace(/mascot\.js.*$/, "");
    return "";
  })();
  var MODEL_DIR = BASE + "mascot3d/";
  var VIEWS = ["front", "side", "back"];

  var ROLES = {
    teacher: { name: "教师端", outfit: "学院风小礼服", actions: ["lecture", "nod", "present", "bow"] },
    student: { name: "学生端", outfit: "卫衣 + 耳机", actions: ["wave", "cheer", "think", "groove"] },
    admin: { name: "管理端", outfit: "科技风发光外套", actions: ["scan", "approve", "alert", "dispatch"] }
  };

  /* ---------------- 姿态字段 ----------------
     x/y/z 整体位移（模型单位，脚底为原点）· yaw/pitch/roll 整体朝向（度）
     sx/sy 以脚底为支点的挤压拉伸
     hYaw/hPitch/hRoll 头（以脖子为支点）
     aL/aR 手臂外展抬起角（0 自然下垂、90 水平、150 上举）
     aLf/aRf 前臂附加弯曲（正值继续外展上举，负值向内收拢）
     aLw/aRw 手臂前摆角（朝观众方向） */
  var POSE0 = {
    x: 0, y: 0, z: 0, yaw: 0, pitch: 0, roll: 0, sx: 1, sy: 1,
    hYaw: 0, hPitch: 0, hRoll: 0,
    aL: 0, aLf: 0, aLw: 0, aR: 0, aRf: 0, aRw: 0
  };

  function env(k) { return k < 0.15 ? k / 0.15 : (k > 0.85 ? (1 - k) / 0.15 : 1); }
  function rad(d) { return d * Math.PI / 180; }

  /* ---------------- 动作表 ---------------- */
  var ACTIONS = {
    /* ============ 教师端 ============ */
    lecture: { label: "讲解", role: "teacher", dur: 3.8, fn: function (p, t, k, fx) {
      var e = env(k), s = Math.sin(t * 2.2);
      p.aL = (40 + 16 * s) * e; p.aLf = (32 + 12 * s) * e; p.aLw = 22 * e;   // 左手抬起比划
      p.aR = (16 - 8 * s) * e; p.aRf = 14 * e;
      p.hRoll = 3 * s * e; p.hPitch = 4 * Math.sin(t * 4.4) * e;
      p.roll = 1.2 * s * e;
      if (fx.once("dots")) fx.spawn("dots", { x: -0.3, y: 0.9, dur: 2.4, size: 0.085 });
    } },
    nod: { label: "点头认可", role: "teacher", dur: 2.6, fn: function (p, t, k, fx) {
      var e = env(k), n = Math.max(0, Math.sin(t * 7));
      p.hPitch = 16 * n * e; p.pitch = 2 * n * e;
      p.aR = 32 * e; p.aRf = 44 * e;
      if (k > 0.45 && fx.once("check")) fx.spawn("check", { x: 0.3, y: 0.93, dur: 1.3, size: 0.13, rise: 0.03 });
    } },
    present: { label: "摊手展示", role: "teacher", dur: 3.2, fn: function (p, t, k, fx) {
      var e = env(k);
      p.aL = 62 * e; p.aR = 62 * e; p.aLf = 46 * e; p.aRf = 46 * e; p.aLw = 26 * e; p.aRw = 26 * e;
      p.hPitch = -6 * e; p.hRoll = 2.5 * Math.sin(t * 2.4) * e;
      p.sy = 1 + 0.02 * e;
    } },
    bow: { label: "致意鞠躬", role: "teacher", dur: 2.8, fn: function (p, t, k, fx) {
      var e = Math.sin(Math.PI * k);
      p.pitch = 17 * e; p.hPitch = 14 * e; p.y = -0.015 * e;
      p.aL = 6 * e; p.aR = 6 * e;
    } },

    /* ============ 学生端 ============ */
    wave: { label: "挥手问好", role: "student", dur: 2.8, fn: function (p, t, k, fx) {
      var e = env(k), s = Math.sin(t * 9);
      p.aR = 100 * e; p.aRw = 16 * e; p.aRf = (28 + 20 * s) * e;   // 上臂侧平举（避开大头），前臂上举左右摆
      p.aL = 8 * e;
      p.hRoll = -7 * e + 2 * s * e; p.roll = 2 * s * e;
      p.y = Math.abs(Math.sin(t * 4.4)) * 0.03 * e;
      if (fx.once("hi")) fx.spawn("hi", { x: 0, y: 1.08, dur: 2.0, size: 0.2, text: "嗨~" });
    } },
    cheer: { label: "欢呼跳起", role: "student", dur: 2.8, fn: function (p, t, k, fx) {
      var e = env(k), s = Math.abs(Math.sin(t * 7));
      p.aL = 108 * e; p.aR = 108 * e; p.aLw = 18 * e; p.aRw = 18 * e; p.aLf = (28 + 12 * s) * e; p.aRf = (28 + 12 * s) * e;
      p.y = 0.09 * s * e; p.sy = 1 + (s - 0.4) * 0.07 * e; p.sx = 1 - (s - 0.4) * 0.05 * e;
      p.hPitch = -6 * e; p.hRoll = 4 * Math.sin(t * 7) * e;
      if (fx.every("note", 0.6, t)) {
        fx.spawn("note", { x: (Math.floor(t / 0.6) % 2 ? 0.3 : -0.3), y: 0.86, dur: 1.3, rise: 0.12, size: 0.11, phase: t });
      }
    } },
    think: { label: "托腮思考", role: "student", dur: 3.6, fn: function (p, t, k, fx) {
      var e = env(k);
      p.aL = 72 * e; p.aLf = -110 * e; p.aLw = 34 * e;          // 左手收拢托到下巴
      p.hRoll = -9 * e; p.hYaw = 14 * e; p.hPitch = 4 * e;
      p.roll = -1.5 * e;
      if (fx.once("q")) fx.spawn("question", { x: 0.3, y: 0.98, dur: 3.0, size: 0.15, rise: 0.03 });
      if (fx.once("dots")) fx.spawn("dots", { x: -0.3, y: 0.95, dur: 3.0, size: 0.16 });
    } },
    groove: { label: "戴耳机律动", role: "student", dur: 3.6, fn: function (p, t, k, fx) {
      var e = env(k), s = Math.sin(t * 5.2);
      p.roll = 4.5 * s * e; p.x = 0.02 * s * e; p.y = Math.abs(s) * 0.03 * e;
      p.hRoll = -6 * s * e; p.hPitch = 3 * Math.abs(s) * e;
      p.aL = (26 + 20 * s) * e; p.aR = (26 - 20 * s) * e; p.aLf = 30 * e; p.aRf = 30 * e;
      if (fx.every("note", 0.6, t)) {
        fx.spawn("note", { x: (Math.floor(t / 0.6) % 2 ? 0.31 : -0.31), y: 0.82, dur: 1.3, rise: 0.14, size: 0.11, phase: t });
      }
    } },

    /* ============ 管理端 ============ */
    scan: { label: "巡检扫描", role: "admin", dur: 3.4, fn: function (p, t, k, fx) {
      var e = env(k);
      p.hYaw = 30 * Math.sin(t * 2.3) * e;                      // 头左右扫视，身体不转
      p.aR = 46 * e; p.aRf = 70 * e; p.aRw = 30 * e;            // 右手搭在额前瞭望
      p.hPitch = -3 * e;
      if (fx.once("dots")) fx.spawn("dots", { x: 0.3, y: 0.95, dur: 2.4, size: 0.16 });
    } },
    approve: { label: "审批通过", role: "admin", dur: 2.6, fn: function (p, t, k, fx) {
      var e = env(k), n = Math.max(0, Math.sin(t * 6));
      p.aR = 104 * e; p.aRw = 18 * e; p.aRf = 30 * e;
      p.hPitch = 12 * n * e; p.y = 0.02 * Math.abs(Math.sin(t * 5)) * e;
      if (fx.once("check")) fx.spawn("check", { x: 0.3, y: 0.93, dur: 1.8, rise: 0.03, size: 0.14 });
    } },
    alert: { label: "异常告警", role: "admin", dur: 2.8, fn: function (p, t, k, fx) {
      var e = env(k);
      p.x = 0.012 * Math.sin(t * 32) * e;
      p.aL = 64 * e; p.aR = 64 * e; p.aLf = 22 * e; p.aRf = 22 * e;
      p.hPitch = -8 * e; p.hRoll = 3 * Math.sin(t * 16) * e;
      if (fx.once("warn")) fx.spawn("warn", { x: 0, y: 1.06, dur: 2.6, size: 0.14 });
    } },
    dispatch: { label: "调度派发", role: "admin", dur: 3.6, fn: function (p, t, k, fx) {
      var e = k < 0.5 ? 2 * k * k : 1 - Math.pow(-2 * k + 2, 2) / 2;
      p.aR = (96 + 10 * Math.sin(t * 3)) * e; p.aRw = 62 * e; p.aRf = 10 * e;   // 右臂前指
      p.aL = 24 * e; p.aLf = 26 * e;
      p.hYaw = -14 * e; p.roll = 1.5 * Math.sin(t * 2.6) * e;
      if (fx.every("note", 0.9, t)) fx.spawn("note", { x: 0.3, y: 0.85, dur: 1.2, rise: 0.1, size: 0.1, phase: t });
    } },

    /* ============ 登录页：三个吉祥物各自的「欢迎使用本系统」 ============
       全部是招手式问候：始终正面（yaw=0），不转身；头顶正上方弹出「欢迎使用」气泡。 */
    welcome_student: { label: "欢迎使用", role: "student", dur: 5.2, fn: function (p, t, k, fx) {
      if (t < 2.6) {                                            // 第一拍：快速挥手
        var e1 = env(t / 2.6), s1 = Math.sin(t * 9);
        p.aR = 100 * e1; p.aRw = 16 * e1; p.aRf = (28 + 20 * s1) * e1; p.aL = 8 * e1;
        p.hRoll = -7 * e1 + 2 * s1 * e1; p.roll = 2 * s1 * e1;
        p.y = Math.abs(Math.sin(t * 4.4)) * 0.03 * e1;
      } else {                                                  // 第二拍：欢呼跳起
        var t2 = t - 2.6, e2 = env(t2 / 2.6), s2 = Math.abs(Math.sin(t2 * 7));
        p.aL = 108 * e2; p.aR = 108 * e2; p.aLw = 18 * e2; p.aRw = 18 * e2; p.aLf = (28 + 12 * s2) * e2; p.aRf = (28 + 12 * s2) * e2;
        p.y = 0.09 * s2 * e2; p.sy = 1 + (s2 - 0.4) * 0.07 * e2; p.sx = 1 - (s2 - 0.4) * 0.05 * e2;
        p.hPitch = -6 * e2; p.hRoll = 4 * Math.sin(t2 * 7) * e2;
        if (fx.every("note", 0.6, t2)) {
          fx.spawn("note", { x: (Math.floor(t2 / 0.6) % 2 ? 0.3 : -0.3), y: 0.86, dur: 1.3, rise: 0.12, size: 0.11, phase: t2 });
        }
      }
      if (fx.once("hi")) fx.spawn("hi", { x: 0, y: 1.08, dur: 2.5, size: 0.2, text: "欢迎使用" });
    } },
    welcome_teacher: { label: "欢迎使用", role: "teacher", dur: 5.6, fn: function (p, t, k, fx) {
      if (t < 2.8) {                                            // 第一拍：慢速挥手
        var e1 = env(t / 2.8), s1 = Math.sin(t * 4.6);
        p.aR = 102 * e1; p.aRw = 16 * e1; p.aRf = (26 + 16 * s1) * e1; p.aL = 6 * e1;
        p.hRoll = -5 * e1 + 1.5 * s1 * e1; p.roll = 1.4 * s1 * e1;
        p.y = Math.abs(Math.sin(t * 2.3)) * 0.012 * e1;
      } else {                                                  // 第二拍：点头致意
        var e2 = Math.sin(Math.PI * Math.min(1, (t - 2.8) / 2.8));
        p.pitch = 15 * e2; p.hPitch = 13 * e2; p.y = -0.015 * e2;
        p.aL = 6 * e2; p.aR = 6 * e2;
      }
      if (fx.once("hi")) fx.spawn("hi", { x: 0, y: 1.08, dur: 3.8, size: 0.2, text: "欢迎使用" });
    } },
    welcome_admin: { label: "欢迎使用", role: "admin", dur: 5.8, fn: function (p, t, k, fx) {
      if (t < 2.9) {                                            // 第一拍：干练挥手
        var e1 = env(t / 2.9), s1 = Math.sin(t * 6.2);
        p.aR = 106 * e1; p.aRw = 18 * e1; p.aRf = (26 + 20 * s1) * e1; p.aL = 8 * e1;
        p.hRoll = -6 * e1 + 1.5 * s1 * e1; p.roll = 1.6 * s1 * e1;
        p.y = Math.abs(Math.sin(t * 3.1)) * 0.018 * e1;
      } else {                                                  // 第二拍：审批通过
        var t2 = t - 2.9, e2 = env(t2 / 2.9), n = Math.max(0, Math.sin(t2 * 6));
        p.aR = 104 * e2; p.aRw = 18 * e2; p.aRf = 30 * e2;
        p.hPitch = 12 * n * e2; p.y = 0.02 * Math.abs(Math.sin(t2 * 5)) * e2;
        if (fx.once("check")) fx.spawn("check", { x: 0.3, y: 0.93, dur: 1.8, rise: 0.03, size: 0.14 });
      }
      if (fx.once("hi")) fx.spawn("hi", { x: 0, y: 1.08, dur: 2.8, size: 0.2, text: "欢迎使用" });
    } }
  };

  /* ---------------- 资源加载（全局缓存，多实例共享） ---------------- */
  var imgCache = {}, imgObj = {}, modelCache = {}, texCache = {}, avatarReady = {};

  function isCrossOrigin(url) {
    return /^https?:\/\//i.test(url) && url.indexOf(location.origin) !== 0;
  }
  function loadImage(url) {
    if (imgCache[url]) return imgCache[url];
    imgCache[url] = new Promise(function (resolve, reject) {
      var im = new Image();
      if (isCrossOrigin(url)) im.crossOrigin = "anonymous";
      im.onload = function () { imgObj[url] = im; resolve(im); };
      im.onerror = function () { reject(new Error("素材加载失败：" + url)); };
      im.src = url;
    });
    return imgCache[url];
  }
  function b64ToBuf(b64) {
    var bin = atob(b64), n = bin.length, u8 = new Uint8Array(n);
    for (var i = 0; i < n; i++) u8[i] = bin.charCodeAt(i);
    return u8.buffer;
  }
  /* 模型：默认取 mascot3d/{role}.json + .bin；
     若页面先定义了 window.MASCOT_MODELS[role] = { meta, bin(base64), tex:{front,side,back} }，
     则优先用它 —— 这样以 file:// 直接打开的页面也能用 */
  function loadModel(role) {
    if (modelCache[role]) return modelCache[role];
    var B = global.MASCOT_MODELS && global.MASCOT_MODELS[role];
    var p;
    if (B && B.meta) {
      p = Promise.resolve({ meta: B.meta, buf: B.bin ? b64ToBuf(B.bin) : null });
    } else {
      p = fetch(MODEL_DIR + role + ".json").then(function (r) {
        if (!r.ok) throw new Error("模型元数据加载失败：" + r.status);
        return r.json();
      }).then(function (meta) {
        return fetch(MODEL_DIR + role + ".bin").then(function (r) {
          if (!r.ok) throw new Error("模型数据加载失败：" + r.status);
          return r.arrayBuffer();
        }).then(function (buf) { return { meta: meta, buf: buf }; });
      });
    }
    modelCache[role] = p;
    return p;
  }
  function texUrl(role, view) {
    var B = global.MASCOT_MODELS && global.MASCOT_MODELS[role];
    if (B && B.tex && B.tex[view]) return B.tex[view];
    return MODEL_DIR + role + "_" + view + ".webp";
  }
  function loadTex(role, view) {
    var key = role + "_" + view;
    if (texCache[key]) return texCache[key];
    texCache[key] = loadImage(texUrl(role, view)).then(function (im) {
      var t = new THREE.Texture(im);
      t.encoding = THREE.LinearEncoding;          // 原样输出，颜色与设计图完全一致
      t.wrapS = t.wrapT = THREE.ClampToEdgeWrapping;
      t.anisotropy = 4;
      t.needsUpdate = true;
      return t;
    });
    return texCache[key];
  }
  /* 预加载某角色的模型与三张贴图 */
  function prepare(role) {
    return Promise.all([loadModel(role)].concat(VIEWS.map(function (v) { return loadTex(role, v); })));
  }
  function preload() {
    return Promise.all(Object.keys(ROLES).map(prepare)).catch(function () { /* 忽略单张失败 */ });
  }

  /* 静态头像：把预生成的头像 PNG 画到 2D 画布，返回 dataURL（未加载完成返回 ""） */
  function avatarUrl(role) {
    var A = global.MASCOT_ASSETS;
    return (A && A[role + "_avatar"]) || BASE + "mascot/" + role + "_avatar.png";
  }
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
    } catch (e) { return ""; }
  }

  /* ---------------- 着色器 ---------------- */
  var VERT = [
    "uniform float uPosScale;",
    "uniform vec3 uPv[5]; uniform vec4 uAx[5];",     // 0 头 1 左上臂 2 左前臂 3 右上臂 4 右前臂
    "attribute vec3 aW; attribute vec2 aE;",
    "varying vec3 vRest; varying vec3 vRestN; varying vec3 vViewN;",
    "vec3 rotAx(vec3 d, vec4 ax, float k){",
    "  float a = ax.w * k;",
    "  float c = cos(a), s = sin(a);",
    "  return d * c + cross(ax.xyz, d) * s + ax.xyz * dot(ax.xyz, d) * (1.0 - c);",
    "}",
    "void main(){",
    "  vec3 p = position * uPosScale;",
    "  vec3 n = normal;",
    "  vRest = p; vRestN = n;",
    /* 弯曲式蒙皮：按权重缩放各关节的转角，肩 / 肘 / 颈处平滑弯曲，不会拉出薄膜 */
    "  vec3 q = p; vec3 nn = n;",
    "  q = uPv[0] + rotAx(q - uPv[0], uAx[0], aW.x);",
    "  nn = rotAx(nn, uAx[0], aW.x);",
    "  float kl = aW.y, klf = aW.y * aE.x;",
    "  q = uPv[2] + rotAx(q - uPv[2], uAx[2], klf);",
    "  q = uPv[1] + rotAx(q - uPv[1], uAx[1], kl);",
    "  nn = rotAx(rotAx(nn, uAx[2], klf), uAx[1], kl);",
    "  float kr = aW.z, krf = aW.z * aE.y;",
    "  q = uPv[4] + rotAx(q - uPv[4], uAx[4], krf);",
    "  q = uPv[3] + rotAx(q - uPv[3], uAx[3], kr);",
    "  nn = rotAx(rotAx(nn, uAx[4], krf), uAx[3], kr);",
    "  vViewN = normalize(normalMatrix * normalize(nn));",
    "  gl_Position = projectionMatrix * modelViewMatrix * vec4(q, 1.0);",
    "}"
  ].join("\n");

  var FRAG = [
    "uniform sampler2D tFront; uniform sampler2D tSide; uniform sampler2D tBack;",
    "uniform mat3 uTexA[4]; uniform vec3 uTexB[4]; uniform int uDebug; uniform vec3 uCamRest;",
    "varying vec3 vRest; varying vec3 vRestN; varying vec3 vViewN;",
    "void main(){",
    "  vec3 n = normalize(vRestN);",
    "  vec3 V = normalize(uCamRest - vRest);            /* 静止坐标系下的视线方向 */",
    "  float vz = V.z, vx = V.x;",
    "  /* 正视程度：几乎正对相机时，前表面完全用正面贴图（与设计图 1:1），",
    "     侧面贴图不参与；转开后才按法线在 正/侧/背 三张贴图之间加权 */",
    "  float fr = smoothstep(0.92, 1.0, vz);",
    "  float wf = pow(max(n.z, 0.0), 2.0) * (0.35 + 0.65 * max(vz, 0.0) * max(vz, 0.0));",
    "  float wb = pow(max(-n.z, 0.0), 2.0) * (0.35 + 0.65 * max(-vz, 0.0) * max(-vz, 0.0));",
    "  float ws = pow(abs(n.x), 2.0) * (0.175 + 2.5 * vx * vx) * (1.0 - fr);",
    "  wf = mix(wf, step(0.0, n.z), fr);",
    "  vec2 uf = (uTexA[0] * vRest + uTexB[0]).xy;",
    "  vec2 us = (uTexA[1] * vRest + uTexB[1]).xy;",
    "  vec2 ub = (uTexA[2] * vRest + uTexB[2]).xy;",
    "  vec3 cs = texture2D(tSide, us).rgb;",
    "  if (uDebug == 1) { gl_FragColor = vec4(n * 0.5 + 0.5, 1.0); return; }",
    "  if (uDebug == 2) { gl_FragColor = vec4(fract(vRest * 2.0), 1.0); return; }",
    "  if (uDebug == 3) { gl_FragColor = vec4(texture2D(tFront, uf).rgb, 1.0); return; }",
    "  if (uDebug == 4) { gl_FragColor = vec4(cs, 1.0); return; }",
    "  if (uDebug == 5) { gl_FragColor = vec4(texture2D(tBack, ub).rgb, 1.0); return; }",
    "  if (uDebug == 6) { gl_FragColor = vec4(wf, ws, wb, 1.0); return; }",
    "  vec3 c = texture2D(tFront, uf).rgb * wf + cs * ws + texture2D(tBack, ub).rgb * wb;",
    "  c /= (wf + ws + wb + 1e-5);",
    "  gl_FragColor = vec4(c, 1.0);",
    "}"
  ].join("\n");

  function buildGeometry(meta, buf) {
    var o = meta.offset, nv = meta.verts, nt = meta.tris;
    var g = new THREE.BufferGeometry();
    g.setAttribute("position", new THREE.BufferAttribute(new Int16Array(buf, o.pos, nv * 3), 3, true));
    g.setAttribute("normal", new THREE.BufferAttribute(new Int8Array(buf, o.nrm, nv * 3), 3, true));
    g.setAttribute("aW", new THREE.BufferAttribute(new Uint8Array(buf, o.w, nv * 3), 3, true));
    g.setAttribute("aE", new THREE.BufferAttribute(new Uint8Array(buf, o.e, nv * 2), 2, true));
    g.setIndex(new THREE.BufferAttribute(new Uint32Array(buf, o.idx, nt * 3), 1));
    g.boundingSphere = new THREE.Sphere(new THREE.Vector3(0, 0.5, 0), 1.5);
    return g;
  }
  function texMat3(t) { return new THREE.Matrix3().set(t.u[0], t.u[1], t.u[2], t.v[0], t.v[1], t.v[2], 0, 0, 0); }
  function texVec3(t) { return new THREE.Vector3(t.u[3], t.v[3], 0); }

  /* ---------------- 特效贴图（canvas 现画） ---------------- */
  function circle(g, x, y, r) { g.beginPath(); g.arc(x, y, r, 0, Math.PI * 2); }
  function roundRect(g, x, y, w, h, r) {
    g.beginPath();
    g.moveTo(x + r, y); g.lineTo(x + w - r, y); g.quadraticCurveTo(x + w, y, x + w, y + r);
    g.lineTo(x + w, y + h - r); g.quadraticCurveTo(x + w, y + h, x + w - r, y + h);
    g.lineTo(x + r, y + h); g.quadraticCurveTo(x, y + h, x, y + h - r);
    g.lineTo(x, y + r); g.quadraticCurveTo(x, y, x + r, y); g.closePath();
  }
  var fxTex = {};
  function fxTexture(kind, text) {
    var key = text ? kind + ":" + text : kind;
    if (fxTex[key]) return fxTex[key];
    var c = document.createElement("canvas"), S = 128, g;
    c.width = c.height = S;
    g = c.getContext("2d");
    if (kind === "check") {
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
    } else if (kind === "hi") {
      var label = text || "嗨~";
      c.width = 224; c.height = 128;
      g = c.getContext("2d");
      g.fillStyle = "#ffffff"; roundRect(g, 8, 18, 208, 76, 26); g.fill();
      g.beginPath(); g.moveTo(96, 92); g.lineTo(84, 122); g.lineTo(124, 92); g.closePath(); g.fill();
      g.fillStyle = "#1e293b"; g.font = "bold 40px sans-serif";
      g.textAlign = "center"; g.textBaseline = "middle"; g.fillText(label, 112, 58);
    }
    var tex = new THREE.CanvasTexture(c);
    tex.encoding = THREE.LinearEncoding;
    tex.userData = { aspect: c.width / c.height };
    fxTex[key] = tex;
    return tex;
  }

  /* ============================================================
     create：构建一个吉祥物实例（独立场景 + 渲染器）
     opts: { canvas, role, view:'full'|'bust', zoom }
     ============================================================ */
  function create(opts) {
    opts = opts || {};
    var canvas = opts.canvas;
    if (!canvas) throw new Error("Mascot.create 需要 canvas");
    var view = opts.view === "bust" ? "bust" : "full";
    var zoom = opts.zoom > 0 ? opts.zoom : 1;
    var role = ROLES[opts.role] ? opts.role : "student";

    var renderer = new THREE.WebGLRenderer({ canvas: canvas, antialias: true, alpha: true });
    renderer.setPixelRatio(Math.min(global.devicePixelRatio || 1, 2));
    renderer.outputEncoding = THREE.LinearEncoding;      // 贴图原样输出
    renderer.setClearColor(0x000000, 0);
    var scene = new THREE.Scene();
    var FOV = 30;
    var camera = new THREE.PerspectiveCamera(FOV, 1, 0.1, 50);
    var target = view === "bust" ? new THREE.Vector3(0, 0.79, 0) : new THREE.Vector3(0, 0.54, 0);
    var baseDist = (view === "bust" ? 1.62 : 2.75) * zoom;
    var needHalfW = view === "bust" ? 0.36 : 0.36;
    var vis = { half: 0.7, halfW: 0.7, yMin: -0.2, yMax: 1.2 };
    var lookX = 0, lookY = 0;

    var PLANE = new THREE.PlaneGeometry(1, 1);
    var mesh = null, meta = null, ready = false;

    function build(res) {
      var m = res[0].meta, buf = res[0].buf;
      var g = buildGeometry(m, buf);
      var mat = new THREE.ShaderMaterial({
        uniforms: {
          uPosScale: { value: m.posScale },
          uPv: { value: [0, 1, 2, 3, 4].map(function () { return new THREE.Vector3(); }) },
          uAx: { value: [0, 1, 2, 3, 4].map(function () { return new THREE.Vector4(0, 0, 1, 0); }) },
          tFront: { value: res[1] }, tSide: { value: res[2] }, tBack: { value: res[3] },
          uTexA: { value: [texMat3(m.tex.front), texMat3(m.tex.side), texMat3(m.tex.back), texMat3(m.tex.sideMir || m.tex.side)] },
          uTexB: { value: [texVec3(m.tex.front), texVec3(m.tex.side), texVec3(m.tex.back), texVec3(m.tex.sideMir || m.tex.side)] },
          uCamRest: { value: new THREE.Vector3(0, 0.5, 3) },
          uDebug: { value: 0 }
        },
        vertexShader: VERT, fragmentShader: FRAG, side: THREE.DoubleSide
      });
      var nw = new THREE.Mesh(g, mat);
      nw.matrixAutoUpdate = false;
      nw.frustumCulled = false;
      if (mesh) { scene.remove(mesh); mesh.geometry.dispose(); mesh.material.dispose(); }
      mesh = nw; meta = m; ready = true;
      scene.add(mesh);
      applyPose(cur);
    }

    var readyPromise = prepare(role).then(build);
    readyPromise.catch(function (e) { console.warn("[Mascot] 3D 模型加载失败：", e && e.message); });

    /* ---------------- 特效 ---------------- */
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
            map: fxTexture(kind, o.text), transparent: true, depthWrite: false, depthTest: false
          });
          var m = new THREE.Mesh(PLANE, mat);
          m.renderOrder = 10;
          scene.add(m);
          fxItems.push({ mesh: m, kind: kind, t: 0, dur: o.dur || 1, o: o });
        }
      };
    }
    function applyFx(it, k) {
      var o = it.o, m = it.mesh, s = o.size || 0.12;
      var asp = (m.material.map && m.material.map.userData && m.material.map.userData.aspect) || 1;
      var x = (o.x || 0) + cur.x, y = (o.y || 0) + cur.y;
      var a = 1, sc = 1, rot = 0, dy = 0;
      switch (it.kind) {
        case "check":
          sc = k < 0.25 ? 0.4 + 0.8 * (k / 0.25) : 1 + 0.08 * Math.sin((k - 0.25) * 9);
          a = k > 0.75 ? (1 - k) / 0.25 : 1; dy = (o.rise || 0) * k; break;
        case "warn":
          a = 0.55 + 0.45 * Math.sin(k * 26); sc = 1 + 0.06 * Math.sin(k * 26);
          x += Math.sin(k * 40) * 0.008; break;
        case "question":
          sc = k < 0.2 ? k / 0.2 : 1; dy = Math.sin(k * 7) * 0.012 + (o.rise || 0) * k;
          a = k > 0.8 ? (1 - k) / 0.2 : 1; rot = Math.sin(k * 5) * 0.12; break;
        case "note":
          dy = (o.rise || 0.08) * k; x += Math.sin(k * 6 + (o.phase || 0)) * 0.03;
          rot = Math.sin(k * 6) * 0.25; a = k < 0.15 ? k / 0.15 : (k > 0.7 ? (1 - k) / 0.3 : 1); break;
        case "dots":
          a = 0.35 + 0.65 * Math.abs(Math.sin(k * 9)); break;
        case "hi":
          sc = k < 0.18 ? 0.5 + 0.6 * (k / 0.18) : 1;
          a = k > 0.8 ? (1 - k) / 0.2 : 1; dy = Math.sin(k * 8) * 0.008; break;
      }
      var half = s * sc * 0.5, halfX = half * asp;
      if (y + dy + half > vis.yMax) dy -= (y + dy + half) - (vis.yMax - 0.02);
      if (y + dy - half < vis.yMin) dy += (vis.yMin + 0.02) - (y + dy - half);
      if (x + halfX > vis.halfW) x -= (x + halfX) - (vis.halfW - 0.02);
      if (x - halfX < -vis.halfW) x += (-vis.halfW + 0.02) - (x - halfX);
      m.position.set(x, y + dy, 0.35);
      m.scale.set(s * sc * asp, s * sc, 1);
      m.rotation.z = rot;
      m.material.opacity = Math.max(0, Math.min(1, a));
    }
    function updateFx(dt) {
      for (var i = fxItems.length - 1; i >= 0; i--) {
        var it = fxItems[i];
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

    /* ---------------- 姿态 → 骨骼矩阵 ---------------- */
    var cur = Object.assign({}, POSE0), tgt = Object.assign({}, POSE0);
    var T = 0, mood = "idle", act = null, lastMood = "idle", poseFix = null;
    var eul = new THREE.Euler(), tmpV = new THREE.Vector3(), invM = new THREE.Matrix4(), q4 = new THREE.Quaternion();

    function setAx(i, pv, rx, ry, rz, order) {
      q4.setFromEuler(eul.set(rx, ry, rz, order || "YXZ"));
      var s = Math.sqrt(q4.x * q4.x + q4.y * q4.y + q4.z * q4.z);
      var u = mesh.material.uniforms;
      u.uPv.value[i].set(pv[0], pv[1], pv[2]);
      if (s < 1e-6) u.uAx.value[i].set(0, 0, 1, 0);
      else u.uAx.value[i].set(q4.x / s, q4.y / s, q4.z / s, 2 * Math.atan2(s, q4.w));
    }
    function applyPose(p) {
      if (!mesh || !meta) return;
      var u = mesh.material.uniforms, pv = meta.pivots;
      /* 身体：以脚底（原点）为支点 */
      var bm = mesh.matrix;
      bm.makeRotationFromEuler(eul.set(rad(p.pitch), rad(p.yaw), rad(p.roll), "YXZ"));
      bm.scale(tmpV.set(p.sx, p.sy, p.sx));
      bm.setPosition(p.x, p.y, p.z);
      mesh.matrixWorldNeedsUpdate = true;
      setAx(0, pv.head, rad(p.hPitch), rad(p.hYaw), rad(p.hRoll));
      /* 左臂（观众左侧，x<0）：外展 = 绕 z 轴负向旋转；前摆 = 绕 x 轴负向旋转。
         顺序 ZXY：先在手臂自身坐标系里前摆，再外展（举起的手臂才会朝前倾） */
      setAx(1, pv.armL, -rad(p.aLw), 0, -rad(p.aL), "ZXY");
      setAx(2, pv.foreL, 0, 0, -rad(p.aLf), "ZXY");
      setAx(3, pv.armR, -rad(p.aRw), 0, rad(p.aR), "ZXY");
      setAx(4, pv.foreR, 0, 0, rad(p.aRf), "ZXY");
      /* 相机在静止坐标系下的位置（视线相关的贴图加权用） */
      invM.copy(bm).invert();
      u.uCamRest.value.copy(camera.position).applyMatrix4(invM);
    }

    function moodPose(p, m, t, fx) {
      p.y = Math.sin(t * 1.6) * 0.012;               // 轻微悬浮
      p.sy = 1 + Math.sin(t * 1.6) * 0.012;          // 呼吸
      p.yaw = Math.sin(t * 0.5) * 2.2;               // 身体极轻微左右摆（不转身）
      p.hRoll = Math.sin(t * 0.9) * 2;
      p.roll = Math.sin(t * 0.7) * 0.8;
      p.aL = 4 + Math.sin(t * 1.6) * 2; p.aR = 4 - Math.sin(t * 1.6) * 2;
      if (m === "thinking") {
        p.hRoll = 7 + Math.sin(t * 1.1) * 2; p.hYaw = 14 * Math.sin(t * 1.3);
        p.aL = 70; p.aLf = -108; p.aLw = 32;
        if (fx.every("dots", 1.6, t)) fx.spawn("dots", { x: 0.3, y: 0.95, dur: 1.4, size: 0.15 });
      } else if (m === "happy") {
        p.y = Math.abs(Math.sin(t * 6)) * 0.04;
        p.aL = 108; p.aR = 108; p.aLw = 18; p.aRw = 18; p.aLf = 28; p.aRf = 28;
        p.hRoll = Math.sin(t * 6) * 3;
      } else if (m === "error") {
        p.x = 0.012 * Math.sin(t * 30);
        p.hRoll = 3 * Math.sin(t * 20);
        p.aL = 50; p.aR = 50;
        if (fx.every("warn", 1.4, t)) fx.spawn("warn", { x: 0, y: 1.06, dur: 1.2, size: 0.13 });
      }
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
          if (act.loop) { act.t = 0; k = 0; scopes.act = {}; act.fn(p, 0, 0, fxScope("act")); }
          else act = null;
        } else act.fn(p, act.t, k, fxScope("act"));
      }
      if (poseFix) { for (key in poseFix) p[key] = poseFix[key]; }
      var a = poseFix ? 1 : 1 - Math.exp(-dt * 12);
      for (key in POSE0) cur[key] += (p[key] - cur[key]) * a;
      applyPose(cur);
      updateFx(dt);
    }

    /* ---------------- 对外接口 ---------------- */
    function setRole(r) {
      if (!ROLES[r] || r === role) return false;
      role = r;
      if (act && ACTIONS[act.name] && ACTIONS[act.name].role !== r) act = null;
      clearFx();
      ready = false;
      readyPromise = prepare(role).then(build);
      readyPromise.catch(function (e) { console.warn("[Mascot] 3D 模型加载失败：", e && e.message); });
      return true;
    }
    function play(name, o) {
      var a = ACTIONS[name];
      if (!a) return false;
      act = { name: name, t: 0, dur: a.dur, fn: a.fn, loop: !!(o && o.loop) };
      scopes.act = {};
      return true;
    }
    function setMood(m) { if (m === "idle" || m === "thinking" || m === "happy" || m === "error") mood = m; }
    function setPose(o) { poseFix = o ? Object.assign({}, o) : null; }
    function actionsFor(r) {
      return ROLES[r || role].actions.map(function (id) { return { id: id, label: ACTIONS[id].label }; });
    }

    var lastW = 0, lastH = 0;
    function resize() {
      var w = canvas.clientWidth || canvas.width || 300;
      var h = canvas.clientHeight || canvas.height || 300;
      if (w === lastW && h === lastH) return;
      lastW = w; lastH = h;
      renderer.setSize(w, h, false);
      var aspect = w / h, dist = baseDist;
      var half = Math.tan(FOV * Math.PI / 360) * dist;
      if (half * aspect < needHalfW) {              // 窄画布：把相机拉远，保证身体完整入镜
        dist = needHalfW / (Math.tan(FOV * Math.PI / 360) * aspect);
        half = Math.tan(FOV * Math.PI / 360) * dist;
      }
      camera.aspect = aspect; camera.updateProjectionMatrix();
      camera.position.set(target.x + lookX, target.y + lookY, dist);
      camera.lookAt(target);
      vis.half = half; vis.halfW = half * aspect;
      vis.yMin = target.y - half; vis.yMax = target.y + half;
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
    function setLook(px, py) { lookX = px * 0.25; lookY = -py * 0.18; lastW = 0; resize(); }
    function dispose() {
      stop(); clearFx();
      scene.traverse(function (o) {
        if (o.geometry) o.geometry.dispose();
        if (o.material && o.material.dispose) o.material.dispose();
      });
      renderer.dispose();
    }

    resize();
    tick(0.016);

    return {
      scene: scene, camera: camera, renderer: renderer,
      ready: readyPromise, isReady: function () { return ready; },
      meta: function () { return meta; },
      debug: function (n) { if (mesh) mesh.material.uniforms.uDebug.value = n | 0; },
      setRole: setRole, play: play, setMood: setMood, setPose: setPose, mood: function () { return mood; },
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
