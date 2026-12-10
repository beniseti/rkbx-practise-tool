// Núcleo de efectos de luces (sin dependencias de Arduino: se prueba también en el PC).
// Implementa el protocolo de docs/protocolo_luces.md con la misma lógica que el simulador
// (src/rkbx_practice/lights/simulator.html), para que el ESP32 se vea igual que el simulador.
#pragma once
#include <stddef.h>
#include <stdint.h>

namespace rl {

struct RGB {
  uint8_t r, g, b;
};

constexpr int MAX_STRIPS = 8;           // tiras (una salida RMT y un pin cada una)
constexpr int MAX_SECTIONS = 8;         // segmentos por tira
constexpr int MAX_PIXELS = 1000;        // píxeles direccionables por tira
constexpr int MAX_ZONES = 64;           // máscara de 64 bits (zonas de TODAS las placas)
constexpr int MAX_GLOBAL_STRIPS = 32;   // tiras de todas las placas juntas (varios ESP32)
constexpr uint64_t ALL_ZONES = ~(uint64_t)0;

// Montaje de una tira (pedido del usuario: poder cambiar tiras, segmentos y LEDs sin reprogramar).
struct StripLayout {
  uint16_t pixels;    // píxeles direccionables (WS2811 de 12 V: 1 píxel = 3 LEDs)
  uint8_t segments;   // zonas en que se divide la tira (a partes iguales)
  uint8_t pin;        // GPIO de datos (lo usa main.cpp; 0 = el de fábrica de ese canal)
  // (sin valores por defecto: el compilador del ESP32 usa C++11 y la struct debe ser un agregado)
};

// Forma de la tira vista desde arriba (diseñador de escenario).
enum class Shape : uint8_t { Line = 0, Arc = 1, Circle = 2, Corner = 3, Rect = 4 };

// Dónde está cada tira en la sala (diseñador de escenario de la app, vista desde arriba).
// x, y: centro de la tira (0..1 del ancho/fondo de la sala); angle: grados (0 = horizontal);
// len: largo de la tira en fracción del ancho de la sala; reverse: el cable de datos entra por el
// otro extremo. Los efectos que recorren el espacio (ola, persecución) usan la x de la sala.
// shape: Shape; bend: grados del arco (Arc) o del giro de la esquina (Corner); split: dónde dobla
// la esquina (0..1 del largo); ratio: ancho/alto del rectángulo (Rect).
// Misma geometría que src/rkbx_practice/lights/layout.py (shape_local) y el simulador.
struct StripGeometry {
  float x, y, angle, len;
  bool reverse;
  uint8_t shape;
  float bend, split, ratio;
};

Shape parseShape(const char* name);       // "line", "arc", "circle", "corner", "rect"
// Punto `t` (0..1 desde la entrada de datos) de la tira, relativo a su centro y sin girar,
// en las mismas unidades que g.len (fracción del ancho de la sala).
void shapeLocal(const StripGeometry& g, float t, float& u, float& v);

enum class Fx : uint8_t {
  None, Color, Off, Pulse, Breathe, Alternate, Chase, Wave, Twinkle,   // fondos
  Flash, Strobe, Rainbow, Build, Prebuild, Identify, Unknown,         // temporales
  Sync,                                                                // re-alinear el beat
  Layout,                                                              // cambiar el montaje
  Brightness                                                           // intensidad máxima
};

// Comando ya interpretado (el JSON se analiza en main.cpp con ArduinoJson).
struct Command {
  Fx fx = Fx::None;
  RGB color{0, 0, 0};
  bool hasColor = false;
  RGB color2{0, 0, 0};
  bool hasColor2 = false;
  float bpm = 0;        // 0 = no indicado
  float beats = 0;      // chase / wave
  float phase = -1;     // <0 = no indicado; 0..1 punto del beat en que se aplica
  float hz = 0;         // strobe
  float speed = 0;      // rainbow
  float density = 0;    // twinkle
  float floor = -1;     // <0 = no indicado; 0..1 brillo de la parte «apagada» (0 = oscuridad total)
  uint32_t durMs = 0;
  uint32_t periodMs = 0;
  uint64_t zoneMask = ALL_ZONES;
  float level = -1;     // Fx::Brightness: intensidad máxima 0..100 %
  float flash = -1;     // Fx::Brightness: intensidad de los destellos (flash, strobe) 0..100 %; <0 = no indicada
  float boost = -1;     // flash / strobe: intensidad propia de este destello 0..100 %; <0 = la de los destellos
  // Solo para Fx::Layout
  uint8_t layoutCount = 0;
  StripLayout layout[MAX_STRIPS] = {};
  bool hasGeometry = false;
  StripGeometry geometry[MAX_STRIPS] = {};
  // Varias placas: numeración común de zonas. globalCount = 0 → esta placa sola.
  uint8_t globalCount = 0;                       // tiras de todas las placas
  uint8_t globalSegs[MAX_GLOBAL_STRIPS] = {};    // partes de cada una
  uint8_t zone0 = 0;                             // 1.ª zona (desde 0) de esta placa
  uint8_t cxCount = 0;
  uint16_t cx[MAX_ZONES] = {};                   // x del centro de cada zona (‰ del ancho)
};

Fx parseFx(const char* name);
// Intensidad máxima (0..100 %) → brillo de FastLED (0..255) con curva perceptiva (cuadrática):
// así los valores bajos se pueden ajustar con detalle (pedido del usuario: sitios muy oscuros).
uint8_t brightnessFromPercent(float pct);
bool parseColor(const char* text, RGB& out);           // nombre (es/en) o #rrggbb
// "all", "odd"/"impares", "even"/"pares", "strip:N"/"tira:N", "section:N"/"seccion:N", "1,5,9".
// Las zonas se numeran tira a tira (tira 1: 1..s1, tira 2: s1+1..). «section:N» = el segmento N
// de cada tira que lo tenga. Devuelve 0 si no hay ninguna zona válida.
uint64_t parseZones(const char* spec, const StripLayout* strips, int n);
// Igual, con solo las partes de cada tira (las de todas las placas, en orden).
uint64_t parseZones(const char* spec, const uint8_t* segments, int n);
uint64_t zonesFromList(const int* list, int n, int totalZones);
// Atajos para montajes uniformes (n tiras × s segmentos).
uint64_t parseZones(const char* spec, int strips, int sections);
uint64_t zonesFromList(const int* list, int n, int strips, int sections);
// Normaliza un montaje (límites) y devuelve el nº de tiras válidas.
int sanitizeLayout(StripLayout* strips, int n);

class Engine {
 public:
  // Montaje uniforme: strips tiras × sections segmentos, pixelsPerStrip píxeles cada una.
  void begin(int strips, int sections, int pixelsPerStrip);
  // Montaje libre: cada tira con sus píxeles y segmentos. Reinicia los efectos.
  void setLayout(const StripLayout* strips, int n);
  // Posición de las tiras en la sala (si no se da: todas horizontales, centradas y apiladas).
  void setGeometry(const StripGeometry* g, int n);
  // Varias placas: partes de todas las tiras, 1.ª zona de esta placa y centro (‰) de cada zona.
  // n = 0 → esta placa sola (zonas desde 1 y centros calculados aquí).
  void setGlobal(const uint8_t* segments, int n, int zone0, const uint16_t* cx, int ncx);
  // Montaje + posición + numeración común de un comando «layout».
  void applyLayout(const Command& c);
  int zone0() const { return zone0_; }
  int localZoneCount() const { return zones_n_; }
  const uint8_t* globalSegments() const { return gSegs_; }
  int globalStripCount() const { return gStrips_; }
  const StripGeometry* geometry() const { return geom_; }
  // x en la sala (0..1) del punto `t` (0..1 desde la entrada de datos) de la tira `strip`.
  float stageX(int strip, float t) const;
  float zoneCenterX(int zone) const { return gCx_[zone] / 1000.0f; }   // zona global (desde 0)
  void apply(const Command& c, uint32_t nowMs);
  // out[s] = píxeles de la tira s (layout[s].pixels, segmentos seguidos).
  void render(uint32_t nowMs, RGB* const* out) const;
  // Intensidad máxima (0..255, ya con la curva) de todo y de los destellos (flash y strobe).
  // Los destellos nunca quedan por debajo de la general: así pueden lucir más que el resto.
  void setBrightness(uint8_t master, uint8_t flash) { master_ = master; flash_ = flash; }
  uint8_t brightness() const { return master_; }
  uint8_t flashBrightness() const { return flash_; }

  int zoneCount() const { return gZones_; }        // zonas de todas las placas
  int stripCount() const { return strips_; }
  const StripLayout* layout() const { return layout_; }
  float lastSyncBpm() const { return lastSyncBpm_; }
  uint32_t commandsApplied() const { return applied_; }

  // Para pruebas y diagnóstico.
  enum class Mode : uint8_t { Solid, Pulse, Breathe, Alternate, Chase, Wave, Twinkle };
  Mode baseMode(int zone) const { return zones_[zone].base.mode; }
  bool hasOverlay(int zone, uint32_t nowMs) const;

 private:
  struct Base {
    Mode mode = Mode::Solid;
    RGB color{0, 0, 0}, color2{0, 0, 0};
    float bpm = 128, beats = 1, density = 0.15f;
    float floor = -1;        // brillo de la parte apagada (pulse/alternate/chase/wave); <0 = el de siempre
    uint32_t periodMs = 4000;
    uint32_t since = 0;      // inicio del reloj de beats (ms)
    uint8_t pos = 0, count = 1;   // chase: posición de la zona en la lista y nº de zonas
  };
  struct Overlay {
    Fx fx = Fx::None;
    RGB color{255, 255, 255};
    uint32_t start = 0, durMs = 0;
    float hz = 12, speed = 0.5f;
    int16_t boost = -1;      // flash / strobe: intensidad propia (0..255); <0 = la de los destellos
  };
  struct Zone {
    Base base, prev;
    uint32_t baseAt = 0;
    Overlay ov;
  };

  RGB baseColor(const Base& b, uint32_t now, int zone, float sx, int strip, uint32_t k) const;
  RGB zoneBase(const Zone& z, uint32_t now, int zone, float sx, int strip, uint32_t k) const;
  RGB ledColorRaw(const Zone& z, uint32_t now, int zone, int i, int n, float x, float sx, int strip,
                  uint32_t k) const;
  RGB ledColor(const Zone& z, uint32_t now, int zone, int i, int n, float x, float sx, int strip,
               uint32_t k) const;
  void defaultGeometry();
  void computeCenters();
  void computeStrip(int s);
  void applySync(const Command& c, uint32_t now);

  int segmentStart(int strip, int seg) const;
  StripLayout layout_[MAX_STRIPS] = {{60, 3, 0}, {60, 3, 0}, {60, 3, 0}};
  int strips_ = 3, zones_n_ = 9, totalPixels_ = 180;
  int zoneStart_[MAX_STRIPS + 1] = {0, 3, 6, 9, 9, 9, 9, 9, 9};
  Zone zones_[MAX_ZONES];
  StripGeometry geom_[MAX_STRIPS] = {};
  bool geomSet_ = false;
  float cos_[MAX_STRIPS] = {}, sin_[MAX_STRIPS] = {};
  uint16_t sx_[MAX_STRIPS][MAX_PIXELS] = {};      // x en la sala de cada luz (1/65535 del ancho)
  // Numeración común (varias placas)
  bool globalSet_ = false;
  uint8_t gSegs_[MAX_GLOBAL_STRIPS] = {};
  int gStrips_ = 3, gZones_ = 9, zone0_ = 0;
  uint16_t gCx_[MAX_ZONES] = {};                  // x del centro de cada zona global (‰)
  float lastSyncBpm_ = 0;
  uint32_t applied_ = 0;
  uint8_t master_ = 255, flash_ = 255;           // intensidad máxima general y de los destellos
};

}  // namespace rl
