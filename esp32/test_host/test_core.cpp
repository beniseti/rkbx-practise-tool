// Pruebas del núcleo de efectos en el PC (sin placa):
//   g++ -std=c++17 -O2 -I rkbx_lights/include rkbx_lights/src/lights_core.cpp test_host/test_core.cpp -o /tmp/t && /tmp/t
#include <math.h>
#include <stdio.h>
#include <stdlib.h>

#include "lights_core.h"

using namespace rl;

static int failures = 0;
#define CHECK(cond)                                                    \
  do {                                                                 \
    if (!(cond)) {                                                     \
      printf("FALLO %s:%d: %s\n", __FILE__, __LINE__, #cond);          \
      ++failures;                                                      \
    }                                                                  \
  } while (0)

static int lum(RGB c) { return c.r + c.g + c.b; }

int main() {
  // --- colores y efectos
  RGB c;
  CHECK(parseColor("rojo", c) && c.r == 255 && c.g == 0);
  CHECK(parseColor("Blue", c) && c.b == 255);
  CHECK(parseColor("#12ab34", c) && c.r == 0x12 && c.g == 0xab && c.b == 0x34);
  CHECK(!parseColor("noexiste", c));
  CHECK(parseFx("chase") == Fx::Chase && parseFx("SYNC") == Fx::Sync && parseFx("xyz") == Fx::Unknown);

  // --- zonas 3×3
  CHECK(parseZones("all", 3, 3) == 0x1FF);
  CHECK(parseZones("impares", 3, 3) == 0b101010101);
  CHECK(parseZones("even", 3, 3) == 0b010101010);
  CHECK(parseZones("strip:2", 3, 3) == 0b000111000);
  CHECK(parseZones("seccion:3", 3, 3) == 0b100100100);
  CHECK(parseZones("1,5,9,12", 3, 3) == 0b100010001);
  int list[] = {2, 8};
  CHECK(zonesFromList(list, 2, 3, 3) == 0b010000010);

  // --- motor
  Engine e;
  e.begin(3, 3, 30);                        // 30 píxeles por tira = 3 secciones de 10
  RGB s0[30], s1[30], s2[30];
  RGB* out[3] = {s0, s1, s2};

  Command cmd;
  cmd.fx = Fx::Color;
  cmd.hasColor = parseColor("azul", cmd.color);
  cmd.zoneMask = parseZones("odd", 3, 3);
  e.apply(cmd, 1000);
  e.render(1200, out);                      // tras el fundido de 150 ms
  CHECK(s0[0].b == 255 && s0[10].b == 0 && s0[20].b == 255);   // zonas 1 y 3 azules, 2 apagada

  // flash temporal sobre el fondo, y vuelve al fondo al acabar
  Command fl;
  fl.fx = Fx::Flash;
  fl.hasColor = parseColor("blanco", fl.color);
  fl.durMs = 200;
  e.apply(fl, 2000);
  e.render(2010, out);
  CHECK(lum(s0[10]) > 600);                 // zona 2 casi blanca
  CHECK(e.hasOverlay(1, 2100) && !e.hasOverlay(1, 2300));
  e.render(2300, out);
  CHECK(lum(s0[10]) == 0 && s0[0].b == 255);

  // pulse alineado con `phase`: en phase 0 el golpe es máximo; medio beat después, mínimo
  Command pu;
  pu.fx = Fx::Pulse;
  pu.hasColor = parseColor("rojo", pu.color);
  pu.bpm = 120;      // 500 ms por beat
  pu.phase = 0.0f;
  e.apply(pu, 10000);
  e.render(10500, out);
  int peak = s0[0].r;
  e.render(10750, out);
  int mid = s0[0].r;
  CHECK(peak > 240 && mid < 120);
  // con phase 0.5 el golpe máximo cae 250 ms después
  pu.phase = 0.5f;
  e.apply(pu, 20000);
  e.render(20400, out);
  int a = s0[0].r;
  e.render(20250, out);
  int b = s0[0].r;
  CHECK(b > a);                             // a los 250 ms empieza un beat nuevo

  // sync: cambia el BPM sin cambiar el efecto
  Command sy;
  sy.fx = Fx::Sync;
  sy.bpm = 130;
  sy.phase = 0;
  e.apply(sy, 21000);
  CHECK(e.baseMode(0) == Engine::Mode::Pulse && e.lastSyncBpm() > 129);

  // chase: en cada paso solo una zona encendida
  Command ch;
  ch.fx = Fx::Chase;
  ch.hasColor = parseColor("naranja", ch.color);
  ch.bpm = 120;
  ch.beats = 1;
  e.apply(ch, 30000);
  e.render(30200, out);
  int litZones = 0;
  RGB* all[3] = {s0, s1, s2};
  for (int z = 0; z < 9; ++z) {
    RGB px = all[z / 3][(z % 3) * 10];
    if (lum(px) > 200) ++litZones;
  }
  CHECK(litZones == 1);

  // alternate: pares e impares opuestos
  Command al;
  al.fx = Fx::Alternate;
  al.hasColor = parseColor("rojo", al.color);
  al.hasColor2 = parseColor("azul", al.color2);
  al.bpm = 120;
  al.phase = 0;
  e.apply(al, 40000);
  e.render(40200, out);                     // primer beat: zonas pares con el color, impares con color2
  CHECK(s0[10].r > 100 && s0[0].b > 50 && s0[0].r == 0);
  e.render(40700, out);                     // siguiente beat: se intercambian
  CHECK(s0[0].r > 100 && s0[10].b > 50 && s0[10].r == 0);

  // wave y twinkle: se mueven (dos instantes distintos dan colores distintos)
  Command wv;
  wv.fx = Fx::Wave;
  wv.hasColor = parseColor("azul", wv.color);
  wv.hasColor2 = parseColor("morado", wv.color2);
  wv.bpm = 128;
  wv.beats = 4;
  e.apply(wv, 50000);
  e.render(50300, out);
  RGB w1 = s1[5];
  e.render(50900, out);
  CHECK(lum(w1) != lum(s1[5]));

  Command tw;
  tw.fx = Fx::Twinkle;
  tw.hasColor = parseColor("blanco", tw.color);
  tw.density = 0.3f;
  tw.bpm = 128;
  e.apply(tw, 60000);
  e.render(60300, out);
  int bright = 0;
  for (int i = 0; i < 30; ++i) bright += lum(s0[i]) > 300;
  CHECK(bright > 0 && bright < 30);

  // build: al final, más LEDs encendidos que al principio
  Command bu;
  bu.fx = Fx::Build;
  bu.hasColor = parseColor("blanco", bu.color);
  bu.durMs = 4000;
  e.apply(bu, 70000);
  auto litCount = [&](uint32_t t) {
    e.render(t, out);
    int n = 0;
    for (int i = 0; i < 10; ++i) n += lum(s0[i]) > 100;
    return n;
  };
  CHECK(litCount(70100) < litCount(73900) || litCount(73900) > 0);

  // efecto desconocido: no rompe nada
  Command un;
  un.fx = parseFx("confeti");
  e.apply(un, 80000);
  e.render(80100, out);
  CHECK(e.commandsApplied() > 10);

  // --- tiras con píxeles que no se reparten exactos (WS2811 12 V, 70 cm ≈ 14 píxeles): 4 + 5 + 5
  Engine u;
  u.begin(3, 3, 14);
  RGB u0[14], u1[14], u2[14];
  RGB* uout[3] = {u0, u1, u2};
  Command oc;
  oc.fx = Fx::Color;
  oc.hasColor = parseColor("azul", oc.color);
  oc.zoneMask = parseZones("odd", 3, 3);
  u.apply(oc, 1000);
  u.render(1200, uout);
  CHECK(u0[3].b == 255 && u0[4].b == 0 && u0[8].b == 0 && u0[9].b == 255 && u0[13].b == 255);
  CHECK(u1[0].b == 0 && u1[4].b == 255 && u1[9].b == 0);   // tira 2: zonas 4 (no), 5 (sí), 6 (no)

  // --- prebuild: la tira se va llenando (a mitad de duración, la primera mitad encendida)
  Engine pb;
  pb.begin(3, 3, 30);
  RGB q0[30], q1[30], q2[30];
  RGB* qout[3] = {q0, q1, q2};
  Command off;
  off.fx = Fx::Off;
  off.zoneMask = parseZones("all", 3, 3);
  pb.apply(off, 0);
  Command pre;
  pre.fx = parseFx("prebuild");
  pre.hasColor = parseColor("rojo", pre.color);
  pre.durMs = 10000;
  pre.zoneMask = parseZones("all", 3, 3);
  pb.apply(pre, 1000);
  pb.render(6000, qout);                     // p = 0,5
  CHECK(pre.fx == Fx::Prebuild);
  CHECK(q0[3].r > 100 && q0[25].r == 0 && q2[5].r > 100 && q2[29].r == 0);
  pb.render(10900, qout);                    // casi al final: toda la tira
  CHECK(q0[28].r > 200);

  // --- montaje libre: cada tira con sus píxeles y segmentos (se cambia en marcha con "layout")
  StripLayout lay[4] = {{10, 2, 0}, {20, 4, 0}, {6, 3, 0}, {8, 1, 0}};
  CHECK(parseZones("strip:2", lay, 4) == 0b0000111100u);          // zonas 3-6
  CHECK(parseZones("section:3", lay, 4) == ((1ull << 4) | (1ull << 8)));   // zona 5 (tira 2) y 9 (tira 3)
  CHECK(parseZones("all", lay, 4) == 0x3FFu);
  Engine lv;
  lv.begin(3, 3, 30);
  Command lc;
  lc.fx = parseFx("layout");
  lc.layoutCount = 4;
  for (int i = 0; i < 4; ++i) lc.layout[i] = lay[i];
  lv.apply(lc, 0);
  CHECK(lv.zoneCount() == 10 && lv.stripCount() == 4);
  RGB m0[10], m1[20], m2[6], m3[8];
  RGB* wout[4] = {m0, m1, m2, m3};
  Command zc;
  zc.fx = Fx::Color;
  zc.hasColor = parseColor("rojo", zc.color);
  zc.zoneMask = parseZones("strip:2", lv.layout(), lv.stripCount());
  lv.apply(zc, 100);
  lv.render(1000, wout);
  CHECK(m1[0].r == 255 && m1[19].r == 255 && m0[0].r == 0 && m3[7].r == 0);
  // límites: demasiadas zonas → se recorta a 32
  StripLayout big[8] = {{300, 8, 0}, {300, 8, 0}, {300, 8, 0}, {300, 8, 0}, {300, 8, 0}, {300, 8, 0}, {300, 8, 0}, {300, 9, 0}};
  CHECK(sanitizeLayout(big, 8) == 8 && big[7].segments == 8);
  Command idc;
  idc.fx = parseFx("identificar");
  lv.apply(idc, 2000);
  lv.render(2100, wout);
  CHECK(idc.fx == Fx::Identify && m0[0].r == 255 && m0[0].g == 255 && m0[0].b == 255);

  // --- intensidad máxima (curva cuadrática: más detalle en valores bajos)
  CHECK(parseFx("brightness") == Fx::Brightness && parseFx("brillo") == Fx::Brightness);
  CHECK(brightnessFromPercent(100) == 255 && brightnessFromPercent(0) == 0);
  CHECK(brightnessFromPercent(50) == 64 && brightnessFromPercent(10) == 3 && brightnessFromPercent(1) == 1);
  Command bc;
  bc.fx = Fx::Brightness;
  bc.level = 30;
  uint32_t before = lv.commandsApplied();
  lv.apply(bc, 3000);                       // el motor no cambia ninguna zona
  CHECK(lv.commandsApplied() == before + 1);

  // --- destellos por encima de la intensidad general (flash, strobe, golpe del drop)
  {
    Engine fe;
    StripLayout one[1] = {{4, 1, 0}};
    fe.setLayout(one, 1);
    RGB fb[4];
    RGB* fo[1] = {fb};
    Command col;
    col.fx = Fx::Color;
    col.color = RGB{255, 255, 255};
    col.hasColor = true;
    fe.apply(col, 0);
    fe.setBrightness(brightnessFromPercent(50), brightnessFromPercent(100));
    fe.render(5000, fo);
    CHECK(fb[0].r == 64);                                // fondo a la intensidad general
    Command fl;
    fl.fx = Fx::Flash;
    fl.color = RGB{255, 0, 0};
    fl.hasColor = true;
    fl.durMs = 1000;
    fe.apply(fl, 6000);
    fe.render(6000, fo);
    CHECK(fb[0].r == 255 && fb[0].g == 0);              // el destello sale al 100 %
    fl.boost = 70;                                       // intensidad propia de este destello
    fe.apply(fl, 7000);
    fe.render(7000, fo);
    CHECK(fb[0].r == brightnessFromPercent(70));
    fl.boost = 10;                                       // nunca por debajo de la general
    fe.apply(fl, 8000);
    fe.render(8000, fo);
    CHECK(fb[0].r == 64);
    Command sb;
    sb.fx = Fx::Strobe;
    sb.durMs = 1000;
    fe.apply(sb, 9000);
    fe.render(9000, fo);
    CHECK(fb[0].r == 255 && fb[0].g == 255);            // strobe encendido al 100 %
    fe.setBrightness(brightnessFromPercent(50), brightnessFromPercent(50));
    fe.render(9001, fo);
    CHECK(fb[0].r == 64);                                // destellos = general
  }

  // --- escenario: posición de las tiras en la sala (vista desde arriba)
  Engine st;
  StripLayout two[2] = {{10, 2, 0}, {10, 2, 0}};
  st.setLayout(two, 2);
  // tira 1 a la izquierda; tira 2 a la derecha, con el cable entrando por la derecha (reverse)
  StripGeometry geo[2] = {{0.25f, 0.5f, 0.0f, 0.4f, false, 0, 0.0f, 0.5f, 2.0f},
                          {0.75f, 0.5f, 0.0f, 0.4f, true, 0, 0.0f, 0.5f, 2.0f}};
  st.setGeometry(geo, 2);
  CHECK(fabsf(st.stageX(0, 0.0f) - 0.05f) < 1e-4f && fabsf(st.stageX(0, 1.0f) - 0.45f) < 1e-4f);
  CHECK(fabsf(st.stageX(1, 0.0f) - 0.95f) < 1e-4f);              // invertida: empieza a la derecha
  // zonas de izquierda a derecha: 1, 2 (tira 1) y luego 4, 3 (tira 2 invertida)
  CHECK(st.zoneCenterX(0) < st.zoneCenterX(1) && st.zoneCenterX(1) < st.zoneCenterX(3) &&
        st.zoneCenterX(3) < st.zoneCenterX(2));
  StripGeometry vert[1] = {{0.5f, 0.5f, 90.0f, 0.8f, false, 0, 0.0f, 0.5f, 2.0f}};   // vertical: misma x en toda la tira
  Engine sv;
  StripLayout one[1] = {{10, 1, 0}};
  sv.setLayout(one, 1);
  sv.setGeometry(vert, 1);
  CHECK(fabsf(sv.stageX(0, 0.0f) - sv.stageX(0, 1.0f)) < 1e-4f);

  // --- formas: arco, círculo, esquina en L y rectángulo (misma geometría que layout.py)
  CHECK(parseShape("arc") == Shape::Arc && parseShape("anillo") == Shape::Circle &&
        parseShape("corner") == Shape::Corner && parseShape("rect") == Shape::Rect &&
        parseShape("otra") == Shape::Line);
  float cu, cv;
  StripGeometry circ = {0.5f, 0.5f, 0.0f, 0.6f, false, (uint8_t)Shape::Circle, 0.0f, 0.5f, 2.0f};
  float r = 0.6f / (2 * 3.14159265f);
  shapeLocal(circ, 0.0f, cu, cv);                                  // empieza abajo
  CHECK(fabsf(cu) < 1e-4f && fabsf(cv - r) < 1e-4f);
  shapeLocal(circ, 0.25f, cu, cv);                                 // un cuarto: a la izquierda
  CHECK(fabsf(cu + r) < 1e-4f && fabsf(cv) < 1e-4f);
  shapeLocal(circ, 0.5f, cu, cv);                                  // mitad: arriba
  CHECK(fabsf(cu) < 1e-4f && fabsf(cv + r) < 1e-4f);
  StripGeometry arc = {0.5f, 0.5f, 0.0f, 0.6f, false, (uint8_t)Shape::Arc, 180.0f, 0.5f, 2.0f};
  float ua, va, ub, vb;
  shapeLocal(arc, 0.0f, ua, va);
  shapeLocal(arc, 0.5f, ub, vb);
  CHECK(ua < 0 && fabsf(ub) < 1e-4f && vb < va);                 // el centro del arco queda arriba
  StripGeometry ele = {0.5f, 0.5f, 0.0f, 1.0f, false, (uint8_t)Shape::Corner, 90.0f, 0.5f, 2.0f};
  shapeLocal(ele, 0.0f, ua, va);
  shapeLocal(ele, 1.0f, ub, vb);
  CHECK(fabsf(ua + 0.25f) < 1e-4f && fabsf(va + 0.25f) < 1e-4f);  // esquina en L centrada
  CHECK(fabsf(ub - 0.25f) < 1e-4f && fabsf(vb - 0.25f) < 1e-4f);
  StripGeometry box = {0.5f, 0.5f, 0.0f, 1.2f, false, (uint8_t)Shape::Rect, 0.0f, 0.5f, 2.0f};
  shapeLocal(box, 0.0f, ua, va);                                 // marco 0,4 × 0,2: esquina sup. izq.
  CHECK(fabsf(ua + 0.2f) < 1e-4f && fabsf(va + 0.1f) < 1e-4f);
  shapeLocal(box, 0.5f, ua, va);                                 // mitad: esquina inf. der.
  CHECK(fabsf(ua - 0.2f) < 1e-4f && fabsf(va - 0.1f) < 1e-4f);
  box.reverse = true;                                            // al revés: empieza por el final
  shapeLocal(box, 1.0f, ub, vb);
  CHECK(fabsf(ub + 0.2f) < 1e-4f && fabsf(vb + 0.1f) < 1e-4f);
  Engine sc;
  StripLayout ring[1] = {{40, 4, 0}};
  sc.setLayout(ring, 1);
  StripGeometry ringG[1] = {circ};
  sc.setGeometry(ringG, 1);
  // anillo: zonas abajo-izq, arriba-izq, arriba-der, abajo-der → persecución 1, 2 a la izquierda
  CHECK(sc.zoneCenterX(0) < 0.5f && sc.zoneCenterX(1) < 0.5f && sc.zoneCenterX(2) > 0.5f &&
        sc.zoneCenterX(3) > 0.5f);

  // --- varias placas: numeración común de zonas
  // Placa 2 de un montaje con 3 tiras de 3 partes (placa 1: tiras 1-2 → zonas 1-6; placa 2: tira 3 → 7-9)
  Engine b2;
  Command ml;
  ml.fx = Fx::Layout;
  ml.layoutCount = 1;
  ml.layout[0] = StripLayout{9, 3, 25};
  ml.globalCount = 3;
  ml.globalSegs[0] = ml.globalSegs[1] = ml.globalSegs[2] = 3;
  ml.zone0 = 6;
  ml.cxCount = 9;
  const uint16_t cxs[9] = {100, 200, 300, 400, 500, 600, 700, 800, 900};
  for (int i = 0; i < 9; ++i) ml.cx[i] = cxs[i];
  b2.apply(ml, 0);
  CHECK(b2.zoneCount() == 9 && b2.localZoneCount() == 3 && b2.zone0() == 6);
  RGB p2[9];
  RGB* p2out[1] = {p2};
  Command odd;
  odd.fx = Fx::Color;
  odd.hasColor = parseColor("verde", odd.color);
  odd.zoneMask = parseZones("odd", b2.globalSegments(), b2.globalStripCount());   // 1,3,5,7,9
  b2.apply(odd, 10);
  b2.render(500, p2out);
  CHECK(p2[0].g == 255 && p2[3].g == 0 && p2[6].g == 255);       // zonas 7 y 9 sí, 8 no
  Command s3;
  s3.fx = Fx::Color;
  s3.hasColor = parseColor("rojo", s3.color);
  s3.zoneMask = parseZones("strip:3", b2.globalSegments(), b2.globalStripCount());
  b2.apply(s3, 20);
  b2.render(600, p2out);
  CHECK(p2[0].r == 255 && p2[8].r == 255);
  Command mc;                                                    // persecución: zona 7 = paso 7 de 9
  mc.fx = Fx::Chase;
  mc.bpm = 60;
  mc.beats = 1;
  mc.hasColor = parseColor("blanco", mc.color);
  b2.apply(mc, 0);
  b2.render(6500, p2out);                                        // paso 6 (desde 0) → zona 7 encendida
  CHECK(p2[0].r > 150 && p2[4].r < 40);
  b2.render(1500, p2out);                                        // paso 1 → otra placa
  CHECK(p2[0].r < 40);

  // --- «floor»: la parte apagada de los efectos (0 = oscuridad total; pedido para los drops)
  Engine fe;
  fe.begin(1, 1, 10);
  Command pf;
  pf.fx = Fx::Pulse;
  pf.hasColor = parseColor("rojo", pf.color);
  pf.bpm = 60;
  pf.floor = 0;
  fe.apply(pf, 0);
  RGB fo[10];
  RGB* flo[1] = {fo};
  fe.render(1010, flo);                       // (tras el fundido de 150 ms entre fondos)
  CHECK(fo[0].r > 240);                       // golpe: luz
  fe.render(1990, flo);
  CHECK(fo[0].r == 0);                        // al final del beat: oscuridad total
  Command pd = pf;
  pd.floor = -1;                              // sin indicar: el brillo mínimo de siempre (25 %)
  fe.apply(pd, 0);
  fe.render(1990, flo);
  CHECK(fo[0].r >= 60);

  if (failures) {
    printf("%d fallos\n", failures);
    return 1;
  }
  printf("OK: núcleo de efectos\n");
  return 0;
}
