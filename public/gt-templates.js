/* Original VaLocker GT templates. Not Riot meshes. Muzzle / blade faces LEFT. */
(function () {
  const KLASSES = ["sidearm", "smg", "shotgun", "rifle", "sniper", "lmg", "melee"];
  const pngCache = {};

  function svgWrap(body, box) {
    return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="${box || "0 0 1280 720"}" preserveAspectRatio="xMidYMid meet" fill="none" stroke="currentColor" stroke-width="3" stroke-linejoin="round" aria-hidden="true">${body}</svg>`;
  }

  function part(id, d) {
    return `<g data-part="${id}" fill="currentColor" fill-opacity="0.1">${d}</g>`;
  }

  function poly(points) {
    return `<polygon points="${points}" />`;
  }

  function rect(x, y, w, h) {
    return `<rect x="${x}" y="${y}" width="${w}" height="${h}" />`;
  }

  const twoD = {
    sidearm:
      part("slide", poly("90,300 430,300 430,360 90,360")) +
      part("frame", poly("120,360 400,360 420,420 280,455 150,420")) +
      part("mag", rect(250, 420, 90, 150)),
    smg:
      part("muzzle", rect(70, 330, 90, 40)) +
      part("barrel", rect(160, 325, 280, 50)) +
      part("receiver", poly("440,300 760,300 780,410 430,410")) +
      part("mag", rect(520, 410, 95, 170)) +
      part("stock", poly("780,315 1180,300 1180,400 780,410")),
    shotgun:
      part("barrel", rect(70, 320, 520, 42)) +
      part("forend", rect(280, 362, 220, 55)) +
      part("receiver", poly("590,300 860,300 880,420 570,420")) +
      part("stock", poly("860,315 1210,290 1210,430 860,420")),
    rifle:
      part("muzzle", rect(60, 332, 110, 36)) +
      part("barrel", rect(170, 326, 340, 48)) +
      part("receiver", poly("510,295 860,295 880,415 490,415")) +
      part("mag", rect(620, 415, 100, 175)) +
      part("grip", poly("780,415 860,415 875,530 790,530")) +
      part("stock", poly("860,310 1220,295 1220,410 860,415")),
    sniper:
      part("muzzle", rect(50, 338, 130, 28)) +
      part("barrel", rect(180, 332, 430, 40)) +
      part("receiver", poly("610,280 920,280 940,420 590,420")) +
      part("mag", rect(700, 420, 80, 130)) +
      part("stock", poly("920,300 1240,285 1240,430 920,420")),
    lmg:
      part("barrel", rect(70, 318, 400, 52)) +
      part("receiver", poly("470,285 860,285 880,430 450,430")) +
      part("mag", rect(560, 430, 160, 160)) +
      part("stock", poly("860,310 1210,300 1210,420 860,430")) +
      part("bipod", poly("220,370 250,370 200,520 160,520") + poly("300,370 330,370 360,520 320,520")),
    melee:
      part("blade", poly("70,300 620,250 640,360 90,410")) +
      part("handle", poly("620,300 1210,330 1190,410 600,400")),
  };

  function isoBox(x, y, w, h, d) {
    const x2 = x + w;
    const y2 = y + h;
    const ox = d * 0.55;
    const oy = d * -0.32;
    return (
      poly(`${x},${y} ${x2},${y} ${x2},${y2} ${x},${y2}`) +
      poly(`${x2},${y} ${x2 + ox},${y + oy} ${x2 + ox},${y2 + oy} ${x2},${y2}`) +
      poly(`${x},${y} ${x2},${y} ${x2 + ox},${y + oy} ${x + ox},${y + oy}`)
    );
  }

  const threeD = {
    sidearm:
      part("slide", isoBox(80, 70, 380, 90, 70)) +
      part("frame", isoBox(420, 180, 300, 120, 75)) +
      part("mag", isoBox(820, 220, 140, 200, 55)),
    smg:
      part("muzzle", isoBox(30, 90, 140, 80, 55)) +
      part("barrel", isoBox(200, 70, 280, 90, 60)) +
      part("receiver", isoBox(500, 50, 280, 150, 75)) +
      part("mag", isoBox(820, 210, 130, 200, 50)) +
      part("stock", isoBox(980, 40, 250, 120, 65)),
    shotgun:
      part("barrel", isoBox(20, 70, 380, 70, 50)) +
      part("forend", isoBox(240, 170, 240, 90, 60)) +
      part("receiver", isoBox(520, 50, 260, 160, 70)) +
      part("stock", isoBox(840, 30, 380, 140, 65)),
    rifle:
      part("muzzle", isoBox(20, 100, 150, 80, 50)) +
      part("barrel", isoBox(190, 70, 300, 90, 55)) +
      part("receiver", isoBox(510, 40, 280, 170, 75)) +
      part("mag", isoBox(820, 220, 140, 190, 55)) +
      part("grip", isoBox(980, 200, 90, 160, 50)) +
      part("stock", isoBox(1080, 30, 170, 140, 60)),
    sniper:
      part("muzzle", isoBox(15, 110, 160, 55, 40)) +
      part("barrel", isoBox(190, 80, 340, 70, 50)) +
      part("receiver", isoBox(550, 35, 280, 175, 70)) +
      part("mag", isoBox(860, 220, 110, 170, 50)) +
      part("stock", isoBox(1000, 25, 250, 150, 65)),
    lmg:
      part("barrel", isoBox(20, 70, 300, 85, 50)) +
      part("receiver", isoBox(340, 40, 300, 170, 75)) +
      part("mag", isoBox(680, 210, 190, 190, 60)) +
      part("stock", isoBox(920, 30, 280, 140, 65)) +
      part("bipod", isoBox(80, 200, 200, 40, 90)),
    melee:
      part("blade", isoBox(40, 50, 520, 90, 40)) +
      part("handle", isoBox(620, 150, 360, 110, 55)),
  };

  function markup(klass, mode) {
    const set = mode === "3d" ? threeD : twoD;
    return svgWrap(set[klass] || set.rifle, mode === "3d" ? "0 0 1280 420" : "0 0 1280 720");
  }

  function mount(el, klass, mode) {
    if (!el) return;
    el.innerHTML = markup(klass, mode);
  }

  function pngKey(klass, mode) {
    return `${mode}:${klass}`;
  }

  function rasterize(klass, mode) {
    const key = pngKey(klass, mode);
    if (pngCache[key]) return Promise.resolve(pngCache[key]);
    const blob = new Blob([markup(klass, mode)], { type: "image/svg+xml" });
    const url = URL.createObjectURL(blob);
    return new Promise((resolve) => {
      const image = new Image();
      image.onload = () => {
        const canvas = document.createElement("canvas");
        canvas.width = 1280;
        canvas.height = 720;
        const ctx = canvas.getContext("2d");
        ctx.fillStyle = "#c8c8c8";
        ctx.fillRect(0, 0, 1280, 720);
        ctx.drawImage(image, 0, 0, 1280, 720);
        URL.revokeObjectURL(url);
        const src = canvas.toDataURL("image/png");
        pngCache[key] = src;
        resolve(src);
      };
      image.onerror = () => {
        URL.revokeObjectURL(url);
        resolve("");
      };
      image.src = url;
    });
  }

  function png(klass, mode) {
    return pngCache[pngKey(klass, mode)] || "";
  }

  KLASSES.forEach((klass) => {
    rasterize(klass, "2d");
  });

  window.ValockerTemplates = {
    markup,
    mount,
    png,
    rasterize,
  };
})();
