// Luces para rkbx-practise-tool en un ESP32 (ESP32-WROOM-32D / "ESP32D").
//
// Recibe comandos JSON por UDP (docs/protocolo_luces.md) y los ejecuta en 3 tiras × 3 secciones.
//   · Recepción: AsyncUDP (por eventos, en la tarea de red) → análisis con ArduinoJson → cola.
//   · Dibujo: en loop() (otro núcleo) se vacía la cola, se calcula cada LED (lights_core) y
//     FastLED lo envía por RMT a las 3 tiras.
//   · Red: Wi-Fi de casa si está configurada y conecta; si no, Wi-Fi propia (config.h).
//   · Wi-Fi sin ahorro de energía (el ahorro añade decenas de ms de latencia).
// También acepta los mismos JSON por el puerto serie (una línea por comando) para probar sin Wi-Fi.
#include <Arduino.h>
#include <ArduinoJson.h>
#include <AsyncUDP.h>
#include <ESPmDNS.h>
#include <Preferences.h>
#include <FastLED.h>
#include <WiFi.h>
#include <esp_wifi.h>
#include <esp_system.h>

#include "config.h"
#include "lights_core.h"

static_assert(sizeof(CRGB) == sizeof(rl::RGB), "CRGB y rl::RGB deben tener la misma forma (r, g, b)");
static_assert(DEFAULT_STRIPS >= 1 && DEFAULT_STRIPS <= rl::MAX_STRIPS, "DEFAULT_STRIPS entre 1 y 4");

// Búferes de tamaño máximo en los 4 canales; cada controlador envía solo los píxeles del montaje.
static CRGB leds[rl::MAX_STRIPS][rl::MAX_PIXELS];
static rl::RGB* ledPtrs[rl::MAX_STRIPS];
static CLEDController* controllers[rl::MAX_STRIPS];
static uint8_t hwPins[rl::MAX_STRIPS];      // pin de cada controlador creado al arrancar
static int hwStrips = 0;                    // controladores creados (no se pueden quitar en marcha)
static uint32_t restartAt = 0;              // reinicio pendiente para aplicar pines nuevos
static const uint8_t kDefaultPins[rl::MAX_STRIPS] = DEFAULT_PINS;
// Copia de las partes de cada tira (de TODAS las placas) para interpretar «zones» en la tarea de
// red (se actualiza desde loop()).
static uint8_t zoneSegs[rl::MAX_GLOBAL_STRIPS];
static volatile int zoneSegsN = 0;
static Preferences prefs;
static rl::Engine engine;
static AsyncUDP udp;
static QueueHandle_t commandQueue;

static volatile uint32_t packetsReceived = 0, packetsInvalid = 0, packetsDropped = 0;

// Registro de comandos en el monitor serie (se escribe desde loop(), nunca desde la tarea de red).
// 0 = nada · 1 = comandos (sin «sync») · 2 = todo. Se cambia escribiendo «v» en el monitor.
static volatile uint8_t logLevel = LOG_COMMANDS;
struct LogLine {
  uint32_t ms;
  bool ok;
  char text[120];
};
static QueueHandle_t logQueue;
static uint32_t statusLedOffAt = 0;

// ---------------------------------------------------------------------------
// JSON → rl::Command
// ---------------------------------------------------------------------------
static bool readColor(JsonVariantConst v, rl::RGB& out) {
  if (v.is<const char*>()) return rl::parseColor(v.as<const char*>(), out);
  if (v.is<JsonArrayConst>()) {
    JsonArrayConst a = v.as<JsonArrayConst>();
    if (a.size() < 3) return false;
    out = rl::RGB{(uint8_t)(a[0] | 0), (uint8_t)(a[1] | 0), (uint8_t)(a[2] | 0)};
    return true;
  }
  return false;
}

static bool parseCommand(const char* data, size_t len, rl::Command& c) {
  JsonDocument doc;
  if (deserializeJson(doc, data, len)) return false;
  const char* fx = doc["fx"] | "";
  if (!*fx) return false;
  c = rl::Command();
  c.fx = rl::parseFx(fx);
  c.hasColor = readColor(doc["color"], c.color);
  c.hasColor2 = readColor(doc["color2"], c.color2);
  c.bpm = doc["bpm"] | 0.0f;                 // "live" ya llega resuelto desde el PC
  c.beats = doc["beats"] | 0.0f;
  c.hz = doc["hz"] | 0.0f;
  c.speed = doc["speed"] | 0.0f;
  c.density = doc["density"] | 0.0f;
  if (!doc["floor"].isNull()) c.floor = doc["floor"] | -1.0f;
  if (!doc["boost"].isNull()) c.boost = doc["boost"] | -1.0f;      // flash / strobe: intensidad propia (%)
  c.durMs = doc["dur_ms"] | (doc["duration_ms"] | 0u);
  c.periodMs = doc["period_ms"] | 0u;
  if (doc["phase"].is<float>()) c.phase = doc["phase"].as<float>();
  JsonVariantConst z = doc["zones"];
  if (z.is<const char*>()) {
    c.zoneMask = rl::parseZones(z.as<const char*>(), zoneSegs, zoneSegsN);
  } else if (z.is<JsonArrayConst>()) {
    int list[rl::MAX_ZONES];
    int n = 0;
    for (JsonVariantConst v : z.as<JsonArrayConst>())
      if (n < rl::MAX_ZONES) list[n++] = v | 0;
    c.zoneMask = rl::zonesFromList(list, n, engine.zoneCount());
  } else if (z.is<int>()) {
    int one = z.as<int>();
    c.zoneMask = rl::zonesFromList(&one, 1, engine.zoneCount());
  }
  if (c.fx == rl::Fx::Brightness) {
    // {"fx":"brightness","level":40,"flash":100}  (0..100 %; «flash» = destellos, opcional)
    c.level = doc["level"] | (doc["value"] | -1.0f);
    if (!doc["flash"].isNull()) c.flash = doc["flash"] | -1.0f;
    return c.level >= 0;
  }
  if (c.fx == rl::Fx::Layout) {
    // {"fx":"layout","strips":[{"leds":14,"segments":3}, …]}
    JsonArrayConst arr = doc["strips"].as<JsonArrayConst>();
    for (JsonVariantConst v : arr) {
      if (c.layoutCount >= rl::MAX_STRIPS) break;
      int px = v["leds"] | (v["pixels"] | 0);
      int seg = v["segments"] | 1;
      int pin = v["pin"] | 0;
      if (!v["x"].isNull()) c.hasGeometry = true;     // posición en la sala (diseñador de escenario)
      c.geometry[c.layoutCount] = rl::StripGeometry{
          v["x"] | 0.5f, v["y"] | 0.5f, v["angle"] | 0.0f, v["len"] | 0.6f, (bool)(v["rev"] | false),
          (uint8_t)rl::parseShape(v["shape"] | "line"), v["bend"] | 0.0f, v["split"] | 0.5f, v["ratio"] | 2.0f};
      c.layout[c.layoutCount++] = rl::StripLayout{(uint16_t)(px < 0 ? 0 : px), (uint8_t)(seg < 0 ? 0 : seg),
                                                  (uint8_t)(pin < 0 ? 0 : pin)};
    }
    // Varias placas: partes de las tiras de todas las placas, 1.ª zona de esta y centros (‰).
    JsonArrayConst segs = doc["segs"].as<JsonArrayConst>();
    for (JsonVariantConst v : segs)
      if (c.globalCount < rl::MAX_GLOBAL_STRIPS) c.globalSegs[c.globalCount++] = (uint8_t)(v | 1);
    c.zone0 = (uint8_t)(doc["zone0"] | 0);
    for (JsonVariantConst v : doc["cx"].as<JsonArrayConst>())
      if (c.cxCount < rl::MAX_ZONES) c.cx[c.cxCount++] = (uint16_t)(v | 500);
    return c.layoutCount > 0;
  }
  return c.zoneMask != 0;
}

static void logPacket(const char* data, size_t len, bool ok, const rl::Command& c) {
  if (logLevel == 0 || !logQueue) return;
  if (ok && c.fx == rl::Fx::Sync && logLevel < 2) return;
  LogLine l;
  l.ms = millis();
  l.ok = ok;
  size_t n = len < sizeof(l.text) - 1 ? len : sizeof(l.text) - 1;
  memcpy(l.text, data, n);
  l.text[n] = 0;
  xQueueSend(logQueue, &l, 0);                // si la cola está llena se pierde la línea, no el comando
}

static void enqueue(const char* data, size_t len) {
  rl::Command c;
  ++packetsReceived;
  bool ok = parseCommand(data, len, c);
  logPacket(data, len, ok, c);
  if (!ok) {
    ++packetsInvalid;
    return;
  }
  if (xQueueSend(commandQueue, &c, 0) != pdTRUE) ++packetsDropped;
}

static void printLog() {
  LogLine l;
  while (logQueue && xQueueReceive(logQueue, &l, 0) == pdTRUE)
    Serial.printf("[%lu.%03lu] %s%s\n", (unsigned long)(l.ms / 1000), (unsigned long)(l.ms % 1000),
                  l.ok ? "" : "INVÁLIDO: ", l.text);
}

// ---------------------------------------------------------------------------
// Red
// ---------------------------------------------------------------------------
static bool stationMode = false;             // con IP de un router (casa o la maestra)
// Red: «home» = Wi-Fi de casa · «master» = esta placa ha creado la Wi-Fi RKBX-LUCES ·
// «client» = unida a la Wi-Fi de otra placa (la maestra). Pedido del usuario: que todas queden en
// la misma red aunque no encuentren la Wi-Fi de casa.
enum class NetMode : uint8_t { Home, Master, Client };
static NetMode netMode = NetMode::Master;
static uint32_t masterSince = 0;             // cuándo empezó a ser maestra (comprobar si hay otra)
static uint32_t lastMasterCheck = 0;
static uint32_t clientLostSince = 0;         // cliente sin conexión desde…
static uint8_t ownApMac[6] = {0};
static char boardId[8] = "000000";          // últimos 3 bytes de la MAC, en hexadecimal
static char hostName[40] = HOSTNAME_PREFIX;

// Potencia de emisión del Wi-Fi (visto en real: «Brownout detector was triggered» al arrancar, al
// encender el Wi-Fi: el pico de consumo hace caer la tensión del ESP32). Se guarda en NVS («txp»):
// 0 = alta (19,5 dBm, la de fábrica), 1 = media (13 dBm), 2 = baja (8,5 dBm).
static uint8_t txLevel = 0;
static void applyTxPower() {
  WiFi.setTxPower(txLevel == 2 ? WIFI_POWER_8_5dBm : txLevel == 1 ? WIFI_POWER_13dBm : WIFI_POWER_19_5dBm);
}

static void makeBoardId() {
  uint64_t mac = ESP.getEfuseMac();         // MAC de fábrica (byte 0 en los bits bajos)
  snprintf(boardId, sizeof(boardId), "%02x%02x%02x", (unsigned)((mac >> 24) & 0xFF),
           (unsigned)((mac >> 32) & 0xFF), (unsigned)((mac >> 40) & 0xFF));
  snprintf(hostName, sizeof(hostName), "%s-%s", HOSTNAME_PREFIX, boardId);
}

// «Buscar placas»: la app envía {"fx":"hello"} a toda la red y cada placa responde a quien
// preguntó con su identificador, nombre, IP y montaje (para saber cuál es cuál).
static bool isHello(const uint8_t* data, size_t len) {
  static const char key[] = "\"hello\"";
  if (len > 64) return false;
  for (size_t i = 0; i + sizeof(key) - 1 <= len; ++i)
    if (memcmp(data + i, key, sizeof(key) - 1) == 0) return true;
  return false;
}

static void replyHello(AsyncUDPPacket& packet) {
  char buf[200];
  IPAddress ip = stationMode ? WiFi.localIP() : WiFi.softAPIP();
  int n = snprintf(buf, sizeof(buf),
                   "{\"rkbx\":\"luces\",\"id\":\"%s\",\"host\":\"%s.local\",\"ip\":\"%u.%u.%u.%u\","
                   "\"strips\":%d,\"zones\":%d,\"zone0\":%d,\"ap\":%s,\"net\":\"%s\"}",
                   boardId, hostName, ip[0], ip[1], ip[2], ip[3], engine.stripCount(),
                   engine.localZoneCount(), engine.zone0(), stationMode ? "false" : "true",
                   netMode == NetMode::Home ? "home" : netMode == NetMode::Master ? "master" : "client");
  if (n > 0) packet.write(reinterpret_cast<const uint8_t*>(buf), (size_t)n);
}

static bool connectStation() {
  if (sizeof(WIFI_STA_SSID) <= 1) {
    Serial.println("Sin Wi-Fi de casa configurada (include/secrets.h)");
    return false;
  }
  WiFi.mode(WIFI_STA);
  applyTxPower();
  WiFi.setHostname(hostName);
#ifdef WIFI_STA_STATIC_IP
  WiFi.config(IPAddress(WIFI_STA_STATIC_IP), IPAddress(WIFI_STA_GATEWAY), IPAddress(WIFI_STA_SUBNET),
              IPAddress(WIFI_STA_GATEWAY));
#endif
  WiFi.begin(WIFI_STA_SSID, WIFI_STA_PASSWORD);
  Serial.printf("Conectando a la Wi-Fi %s", WIFI_STA_SSID);
  uint32_t start = millis();
  while (WiFi.status() != WL_CONNECTED && millis() - start < WIFI_STA_TIMEOUT_MS) {
    delay(250);
    Serial.print('.');
  }
  if (WiFi.status() != WL_CONNECTED) {
    Serial.println("\nNo conecta: se busca otra placa (maestra)");
    WiFi.disconnect(true);
    delay(100);
    return false;
  }
  WiFi.setAutoReconnect(true);                // si se cae el router, vuelve sola
  Serial.printf("\nConectado a %s · IP %s\n", WIFI_STA_SSID, WiFi.localIP().toString().c_str());
  return true;
}

// ¿Hay ya una placa maestra (Wi-Fi RKBX-LUCES)? Devuelve el índice del escaneo con más señal o -1.
static int findMaster(int found) {
  int best = -1;
  for (int i = 0; i < found; ++i)
    if (WiFi.SSID(i) == WIFI_AP_SSID && (best < 0 || WiFi.RSSI(i) > WiFi.RSSI(best))) best = i;
  return best;
}

// Sin Wi-Fi de casa: unirse a la Wi-Fi de otra placa. Antes de rendirse espera un tiempo distinto
// en cada placa (sale de su identificador): si arrancan todas a la vez, solo una se hace maestra.
static bool joinMaster() {
  WiFi.mode(WIFI_STA);
  applyTxPower();
  WiFi.setHostname(hostName);
  uint32_t backoff = 500 + (uint32_t)(strtoul(boardId, nullptr, 16) % 4000);
  for (int attempt = 0; attempt < 2; ++attempt) {
    Serial.println("Buscando la Wi-Fi de otra placa (" WIFI_AP_SSID ")…");
    int i = findMaster(WiFi.scanNetworks());
    if (i >= 0) {
      WiFi.begin(WIFI_AP_SSID, WIFI_AP_PASSWORD, WiFi.channel(i), WiFi.BSSID(i));
      WiFi.scanDelete();
      uint32_t start = millis();
      while (WiFi.status() != WL_CONNECTED && millis() - start < 10000) delay(250);
      if (WiFi.status() == WL_CONNECTED) {
        WiFi.setAutoReconnect(true);
        Serial.printf("Unida a la placa maestra · IP %s\n", WiFi.localIP().toString().c_str());
        return true;
      }
      WiFi.disconnect(true);
      delay(100);
    }
    WiFi.scanDelete();
    if (attempt == 0) delay(backoff);
  }
  return false;
}

static void startAccessPoint() {
  // AP + STA: la maestra puede comprobar si otra placa también se ha hecho maestra a la vez.
  WiFi.mode(WIFI_AP_STA);
  applyTxPower();
  IPAddress ip(WIFI_AP_IP);
  WiFi.softAPConfig(ip, ip, IPAddress(255, 255, 255, 0));
  WiFi.softAP(WIFI_AP_SSID, WIFI_AP_PASSWORD, WIFI_AP_CHANNEL, 0, 8);   // PC + hasta 7 placas
  WiFi.softAPmacAddress(ownApMac);
  Serial.printf("Placa maestra: Wi-Fi %s (clave %s) · IP %s\n", WIFI_AP_SSID, WIFI_AP_PASSWORD,
                WiFi.softAPIP().toString().c_str());
}

// Dos maestras a la vez (arrancaron juntas): la de MAC más alta se reinicia y se une a la otra.
// Solo durante el primer minuto, para no interrumpir las luces después (escanear cambia de canal).
static void checkOtherMaster(uint32_t now) {
  if (netMode != NetMode::Master || now - masterSince > 60000) return;
  int16_t n = WiFi.scanComplete();
  if (n == WIFI_SCAN_RUNNING) return;
  if (n >= 0) {
    for (int i = 0; i < n; ++i) {
      if (WiFi.SSID(i) != WIFI_AP_SSID) continue;
      const uint8_t* other = WiFi.BSSID(i);
      if (other && memcmp(other, ownApMac, 6) != 0 && memcmp(other, ownApMac, 6) < 0) {
        Serial.println("Hay otra placa maestra: me reinicio para unirme a ella");
        WiFi.scanDelete();
        restartAt = now + 200;
        return;
      }
    }
    WiFi.scanDelete();
  }
  if (now - lastMasterCheck >= 15000) {
    lastMasterCheck = now;
    WiFi.scanNetworks(true);                  // en segundo plano
  }
}

// Unida a una maestra que desaparece: tras 20 s sin conexión, reiniciar (buscará otra vez la Wi-Fi
// de casa, otra maestra o se hará maestra ella).
static void checkClient(uint32_t now) {
  if (netMode != NetMode::Client) return;
  if (WiFi.status() == WL_CONNECTED) {
    clientLostSince = 0;
  } else if (!clientLostSince) {
    clientLostSince = now ? now : 1;
  } else if (now - clientLostSince > 20000) {
    Serial.println("Sin la placa maestra desde hace 20 s: reiniciando");
    restartAt = now + 100;
  }
}

static void startNetwork() {
  makeBoardId();
  Serial.printf("Placa %s\n", boardId);
  stationMode = connectStation();
  netMode = NetMode::Home;
  if (!stationMode) {
    if (joinMaster()) {                       // la Wi-Fi de otra placa
      stationMode = true;
      netMode = NetMode::Client;
    } else {                                  // ninguna: esta es la maestra
      startAccessPoint();
      netMode = NetMode::Master;
      masterSince = millis();
      lastMasterCheck = masterSince;
    }
  }
  if (MDNS.begin(hostName)) {
    MDNS.addService("rkbx-luces", "udp", UDP_PORT);
    MDNS.addServiceTxt("rkbx-luces", "udp", "id", (const char*)boardId);   // (const: evita la ambigüedad con la versión char*)
    Serial.printf("mDNS: %s.local\n", hostName);
  }
  WiFi.setSleep(false);
  esp_wifi_set_ps(WIFI_PS_NONE);              // sin ahorro de energía: menos latencia

  if (udp.listen(UDP_PORT)) {
    Serial.printf("Escuchando UDP en el puerto %d\n", UDP_PORT);
    udp.onPacket([](AsyncUDPPacket packet) {
      if (isHello(packet.data(), packet.length())) {
        replyHello(packet);
        return;
      }
      enqueue(reinterpret_cast<const char*>(packet.data()), packet.length());
    });
  } else {
    Serial.println("ERROR: no se pudo abrir el puerto UDP");
  }
}

// ---------------------------------------------------------------------------
// Serie: los mismos JSON, una línea por comando (para probar sin Wi-Fi).
// ---------------------------------------------------------------------------
static bool serialCommand(char* line);   // órdenes de diagnóstico (más abajo)

static void readSerial() {
  static char line[512];
  static size_t used = 0;
  while (Serial.available()) {
    char ch = (char)Serial.read();
    if (ch == '\n' || ch == '\r') {
      line[used] = 0;
      if (used == 1 && (line[0] == 'v' || line[0] == 'V')) {
        logLevel = (logLevel + 1) % 3;
        Serial.printf("Registro de comandos: %s\n",
                      logLevel == 0 ? "desactivado" : logLevel == 1 ? "comandos (sin sync)" : "todo (con sync)");
      } else if (used && !serialCommand(line)) {
        enqueue(line, used);
      }
      used = 0;
    } else if (used < sizeof(line) - 1) {
      line[used++] = ch;
    }
  }
}

// ---------------------------------------------------------------------------
// ---------------------------------------------------------------------------
// Montaje (tiras, píxeles y segmentos): se guarda en la memoria del ESP32 (NVS)
// ---------------------------------------------------------------------------
// FastLED necesita el pin al compilar: un caso por cada pin que se puede elegir en la app
// (misma lista que CHANNEL_PINS / PINES en src/rkbx_practice/lights/layout.py).
// Velocidad de la tira: WS2811 a 800 kHz (normal) o 400 kHz (algunas tiras de 12 V). Se elige
// sin reprogramar (orden «khz 400» en el monitor serie) y se guarda en NVS («khz»).
static bool slowStrips = false;
static uint16_t framesPerSecond = FRAMES_PER_SECOND;
static bool wifiDisabled = false;

static CLEDController* addStrip(uint8_t pin, CRGB* data) {
#define RKBX_PIN(P)                                                          \
  case P:                                                                    \
    return slowStrips ? &FastLED.addLeds<WS2811_400, P, COLOR_ORDER>(data, 1) \
                      : &FastLED.addLeds<LED_TYPE, P, COLOR_ORDER>(data, 1);
  switch (pin) {
    RKBX_PIN(4) RKBX_PIN(13) RKBX_PIN(14) RKBX_PIN(16) RKBX_PIN(17) RKBX_PIN(18) RKBX_PIN(19)
    RKBX_PIN(21) RKBX_PIN(22) RKBX_PIN(23) RKBX_PIN(25) RKBX_PIN(26) RKBX_PIN(27) RKBX_PIN(32)
    RKBX_PIN(33)
    default: return nullptr;
  }
#undef RKBX_PIN
}

static bool validPin(uint8_t pin) {
  static const uint8_t ok[] = {4, 13, 14, 16, 17, 18, 19, 21, 22, 23, 25, 26, 27, 32, 33};
  for (uint8_t p : ok)
    if (p == pin) return true;
  return false;
}

// Pines válidos y sin repetir (si no, el de fábrica de ese canal o el primero libre).
static void fixPins(rl::StripLayout* l, int n) {
  static const uint8_t ok[] = {25, 26, 27, 14, 32, 33, 13, 4, 16, 17, 18, 19, 21, 22, 23};
  for (int s = 0; s < n; ++s) {
    auto used = [&](uint8_t p) {
      for (int k = 0; k < s; ++k)
        if (l[k].pin == p) return true;
      return false;
    };
    if (!validPin(l[s].pin) || used(l[s].pin)) l[s].pin = kDefaultPins[s];
    if (used(l[s].pin))
      for (uint8_t p : ok)
        if (!used(p)) {
          l[s].pin = p;
          break;
        }
  }
}

// Crea un controlador por tira con su pin (solo al arrancar: FastLED no permite quitarlos).
// ---------------------------------------------------------------------------
// Envío a las tiras
// ---------------------------------------------------------------------------
static uint8_t outBrightness = BRIGHTNESS;   // brillo global (0-255), lo aplica el envío

#if LED_OUTPUT_BITBANG
#include "soc/gpio_struct.h"

static portMUX_TYPE ledMux = portMUX_INITIALIZER_UNLOCKED;
static uint8_t wireOrder[3] = {0, 1, 2};     // byte n del cable = canal wireOrder[n] (0=R 1=G 2=B)
static uint8_t wireBuf[rl::MAX_PIXELS * 3];

static inline uint32_t IRAM_ATTR cycles() {
  uint32_t c;
  __asm__ __volatile__("rsr %0, ccount" : "=a"(c));
  return c;
}

// WS2811: cada bit es un pulso alto (corto = 0, largo = 1) dentro de un periodo fijo. Se
// genera contando ciclos de la CPU con las interrupciones desactivadas en este núcleo (el
// Wi-Fi va en el otro), en IRAM para no depender de la caché de la flash.
static void IRAM_ATTR sendWire(uint8_t pin, const uint8_t* d, size_t n, uint32_t t0h, uint32_t t1h,
                               uint32_t period) {
  const bool hi = pin >= 32;
  const uint32_t mask = 1u << (hi ? pin - 32 : pin);
  volatile uint32_t* set = hi ? &GPIO.out1_w1ts.val : &GPIO.out_w1ts;
  volatile uint32_t* clr = hi ? &GPIO.out1_w1tc.val : &GPIO.out_w1tc;
  portENTER_CRITICAL(&ledMux);
  uint32_t t = cycles();
  for (size_t i = 0; i < n; ++i) {
    uint8_t b = d[i];
    for (int k = 0; k < 8; ++k) {
      uint32_t th = (b & 0x80) ? t1h : t0h;
      b <<= 1;
      while (cycles() - t < period) {
      }
      t = cycles();
      *set = mask;
      while (cycles() - t < th) {
      }
      *clr = mask;
    }
  }
  while (cycles() - t < period) {
  }
  portEXIT_CRITICAL(&ledMux);
}

static void setupWire() {
  const char* o = WIRE_ORDER;
  for (int k = 0; k < 3 && o[k]; ++k) wireOrder[k] = o[k] == 'R' ? 0 : (o[k] == 'G' ? 1 : 2);
}

static void showLeds() {
  // Tiempos (ns) como FastLED: 800 kHz → 0: 320 alto + 960 bajo, 1: 640 + 640.
  // 400 kHz (tiras lentas) → el doble.
  const uint32_t mhz = getCpuFrequencyMhz();
  const uint32_t f = slowStrips ? 2 : 1;
  const uint32_t t0h = 320 * f * mhz / 1000, t1h = 640 * f * mhz / 1000, period = 1280 * f * mhz / 1000;
  const rl::StripLayout* l = engine.layout();
  for (int s = 0; s < hwStrips && s < engine.stripCount(); ++s) {
    int n = l[s].pixels;
    const uint8_t* px = reinterpret_cast<const uint8_t*>(leds[s]);
    for (int i = 0; i < n; ++i)
      for (int k = 0; k < 3; ++k)
        wireBuf[i * 3 + k] = (uint8_t)((px[i * 3 + wireOrder[k]] * (outBrightness + 1)) >> 8);
    sendWire(hwPins[s], wireBuf, (size_t)n * 3, t0h, t1h, period);
  }
  // Las tiras guardan el color cuando la línea queda en bajo > 50 µs (siguiente fotograma: ms).
}

#else
static void showLeds() { FastLED.show(); }
#endif

// La intensidad máxima la aplica el motor luz a luz (los destellos pueden ir por encima);
// el envío a las tiras va siempre al 100 %.
static void setOutBrightness(uint8_t master, uint8_t flash) {
  engine.setBrightness(master, flash);
  outBrightness = 255;
#if !LED_OUTPUT_BITBANG
  FastLED.setBrightness(255);
#endif
}

static void createControllers() {
  const rl::StripLayout* l = engine.layout();
  hwStrips = 0;
  for (int s = 0; s < engine.stripCount(); ++s) {
#if LED_OUTPUT_BITBANG
    if (!validPin(l[s].pin)) continue;
    pinMode(l[s].pin, OUTPUT);
    digitalWrite(l[s].pin, LOW);
    controllers[s] = nullptr;
    hwPins[s] = l[s].pin;
    ++hwStrips;
#else
    controllers[s] = addStrip(l[s].pin, leds[s]);
    hwPins[s] = l[s].pin;
    if (controllers[s]) ++hwStrips;
#endif
  }
}

static bool needsRestart(const rl::StripLayout* l, int n) {
  if (n != hwStrips) return true;
  for (int s = 0; s < n; ++s)
    if (l[s].pin != hwPins[s]) return true;
  return false;
}

// Aplica píxeles y partes al momento (los pines no cambian hasta reiniciar).
static void useLayout() {
  int n = engine.stripCount();
  const rl::StripLayout* l = engine.layout();
  for (int s = 0; s < rl::MAX_STRIPS; ++s) {
    fill_solid(leds[s], rl::MAX_PIXELS, CRGB::Black);
    if (s < hwStrips && controllers[s]) controllers[s]->setLeds(leds[s], s < n ? l[s].pixels : 1);
  }
  int gn = engine.globalStripCount();
  for (int s = 0; s < rl::MAX_GLOBAL_STRIPS; ++s) zoneSegs[s] = s < gn ? engine.globalSegments()[s] : 0;
  zoneSegsN = gn;
  showLeds();
}

static void printLayout(const char* why) {
  int n = engine.stripCount();
  Serial.printf("Placa %s · montaje (%s): %d tiras, zonas %d-%d de %d:", boardId, why, n,
                engine.zone0() + 1, engine.zone0() + engine.localZoneCount(), engine.zoneCount());
  for (int s = 0; s < n; ++s)
    Serial.printf(" [tira %d: pin %d, %d píxeles, %d partes]", s + 1, engine.layout()[s].pin,
                  engine.layout()[s].pixels, engine.layout()[s].segments);
  Serial.println();
}

// NVS «layout2»: n, y por tira: píxeles (2 bytes), partes, pin.
static void saveLayout(const rl::StripLayout* l, int n) {
  uint8_t buf[1 + rl::MAX_STRIPS * 4];
  buf[0] = (uint8_t)n;
  for (int s = 0; s < n; ++s) {
    buf[1 + s * 4] = l[s].pixels & 0xFF;
    buf[2 + s * 4] = l[s].pixels >> 8;
    buf[3 + s * 4] = l[s].segments;
    buf[4 + s * 4] = l[s].pin;
  }
  prefs.putBytes("layout2", buf, 1 + n * 4);
}

static void loadLayout() {
  rl::StripLayout l[rl::MAX_STRIPS];
  int n = 0;
  uint8_t buf[1 + rl::MAX_STRIPS * 4];
  size_t got = prefs.getBytes("layout2", buf, sizeof(buf));
  if (got >= 5 && buf[0] >= 1 && buf[0] <= rl::MAX_STRIPS && got >= (size_t)(1 + buf[0] * 4)) {
    n = buf[0];
    for (int s = 0; s < n; ++s)
      l[s] = rl::StripLayout{(uint16_t)(buf[1 + s * 4] | (buf[2 + s * 4] << 8)), buf[3 + s * 4],
                             buf[4 + s * 4]};
  } else {
    n = DEFAULT_STRIPS;
    for (int s = 0; s < n; ++s) l[s] = rl::StripLayout{DEFAULT_PIXELS, DEFAULT_SEGMENTS, kDefaultPins[s]};
  }
  fixPins(l, n);
  engine.setLayout(l, n);
}

// Posición de las tiras en la sala: NVS «geom3» (n y 9 floats por tira: x, y, ángulo, largo,
// al revés, forma, curva, dónde dobla, proporción).
constexpr int GEOM_F = 9;
static void saveGeometry(const rl::StripGeometry* g, int n) {
  float buf[rl::MAX_STRIPS * GEOM_F];
  for (int s = 0; s < n; ++s) {
    float* b = buf + s * GEOM_F;
    b[0] = g[s].x, b[1] = g[s].y, b[2] = g[s].angle, b[3] = g[s].len, b[4] = g[s].reverse ? 1.0f : 0.0f;
    b[5] = g[s].shape, b[6] = g[s].bend, b[7] = g[s].split, b[8] = g[s].ratio;
  }
  prefs.putUChar("geomn", (uint8_t)n);
  prefs.putBytes("geom3", buf, sizeof(float) * GEOM_F * n);
}

static void loadGeometry() {
  int n = prefs.getUChar("geomn", 0);
  if (n < 1 || n > rl::MAX_STRIPS) return;
  float buf[rl::MAX_STRIPS * GEOM_F];
  if (prefs.getBytes("geom3", buf, sizeof(buf)) < sizeof(float) * GEOM_F * n) return;
  rl::StripGeometry g[rl::MAX_STRIPS];
  for (int s = 0; s < n; ++s) {
    const float* b = buf + s * GEOM_F;
    g[s] = rl::StripGeometry{b[0], b[1], b[2], b[3], b[4] > 0.5f, (uint8_t)b[5], b[6], b[7], b[8]};
  }
  engine.setGeometry(g, n);
}

// Varias placas: numeración común de zonas. NVS «glob»: n, partes de cada tira, 1.ª zona, nº de
// centros y centros (‰, 2 bytes). n = 0 → esta placa sola.
static void saveGlobal(const rl::Command& c) {
  uint8_t buf[3 + rl::MAX_GLOBAL_STRIPS + 2 * rl::MAX_ZONES];
  size_t k = 0;
  buf[k++] = c.globalCount;
  for (int i = 0; i < c.globalCount; ++i) buf[k++] = c.globalSegs[i];
  buf[k++] = c.zone0;
  buf[k++] = c.cxCount;
  for (int i = 0; i < c.cxCount; ++i) {
    buf[k++] = c.cx[i] & 0xFF;
    buf[k++] = c.cx[i] >> 8;
  }
  prefs.putBytes("glob", buf, k);
}

static void loadGlobal() {
  uint8_t buf[3 + rl::MAX_GLOBAL_STRIPS + 2 * rl::MAX_ZONES];
  size_t got = prefs.getBytes("glob", buf, sizeof(buf));
  if (got < 3 || buf[0] == 0 || buf[0] > rl::MAX_GLOBAL_STRIPS) return;
  int n = buf[0];
  if (got < (size_t)(n + 3)) return;
  int zone0 = buf[1 + n], ncx = buf[2 + n];
  if (ncx > rl::MAX_ZONES || got < (size_t)(n + 3 + 2 * ncx)) ncx = 0;
  uint16_t cx[rl::MAX_ZONES];
  for (int i = 0; i < ncx; ++i) cx[i] = buf[3 + n + 2 * i] | (buf[4 + n + 2 * i] << 8);
  engine.setGlobal(buf + 1, n, zone0, cx, ncx);
}

static void applyCommand(const rl::Command& c, uint32_t now) {
  if (c.fx == rl::Fx::Brightness) {
    float pct = c.level > 100 ? 100 : c.level;
    uint8_t savedFlash = prefs.getUChar("flashb", 100);
    float fl = c.flash >= 0 ? (c.flash > 100 ? 100 : c.flash) : (savedFlash <= 100 ? savedFlash : 100);
    setOutBrightness(rl::brightnessFromPercent(pct), rl::brightnessFromPercent(fl));
    if ((int)(pct + 0.5f) != prefs.getUChar("bright", 255)) prefs.putUChar("bright", (uint8_t)(pct + 0.5f));
    if ((int)(fl + 0.5f) != savedFlash) prefs.putUChar("flashb", (uint8_t)(fl + 0.5f));
    Serial.printf("Intensidad máxima: %.0f %% · destellos %.0f %% (guardada)\n", pct, fl);
    return;
  }
  if (c.fx == rl::Fx::Layout) {
    rl::StripLayout l[rl::MAX_STRIPS];
    int n = c.layoutCount;
    for (int s = 0; s < n; ++s) l[s] = c.layout[s];
    n = rl::sanitizeLayout(l, n);
    fixPins(l, n);
    saveLayout(l, n);
    if (c.hasGeometry) saveGeometry(c.geometry, n);
    saveGlobal(c);
    if (needsRestart(l, n)) {                 // otros pines u otro nº de tiras: reiniciar
      Serial.println("Montaje con otros pines u otro número de tiras: guardado, reiniciando…");
      restartAt = now + 300;
      return;
    }
    rl::Command fixed = c;                    // montaje ya saneado (pines corregidos)
    fixed.layoutCount = (uint8_t)n;
    for (int s = 0; s < n; ++s) fixed.layout[s] = l[s];
    engine.applyLayout(fixed);
    useLayout();
    printLayout("nuevo, guardado");
    return;
  }
  engine.apply(c, now);
  if (c.fx != rl::Fx::Sync) {
    digitalWrite(STATUS_LED_PIN, HIGH);
    statusLedOffAt = now + 30;
  }
}

static void bootAnimation() {
  // Barrido corto para comprobar el cableado: tira 1 roja, 2 verde, 3 azul, 4 blanca…
  const CRGB colors[rl::MAX_STRIPS] = {CRGB::Red,    CRGB::Green, CRGB::Blue,   CRGB::White,
                                       CRGB::Yellow, CRGB::Cyan,  CRGB::Purple, CRGB::Orange};
  for (int s = 0; s < engine.stripCount(); ++s) {
    for (int i = 0; i < engine.layout()[s].pixels; ++i) {
      leds[s][i] = colors[s];
      showLeds();
      delay(engine.layout()[s].pixels > 100 ? 2 : 40);   // barrido visible sin tardar mucho
    }
  }
  delay(300);
  for (int s = 0; s < rl::MAX_STRIPS; ++s) fill_solid(leds[s], rl::MAX_PIXELS, CRGB::Black);
  showLeds();
}

// ---------------------------------------------------------------------------
// Órdenes de diagnóstico por el monitor serie (pedido: luces que se encienden al azar).
//   ?            ayuda
//   khz 400|800  velocidad de la tira (se guarda y reinicia)
//   fps N        fotogramas por segundo (10-400, solo hasta reiniciar)
//   pixels N     puntos de luz de todas las tiras (se guarda; luego ponlo igual en «Mis tiras»)
//   rojo / verde / azul / blanco / negro   toda la tira de un color fijo
//   wifi off     apaga el Wi-Fi (para ver si interfiere); «wifi on» reinicia
//   tx bajo|medio|alto potencia de emisión del Wi-Fi (menos picos de consumo); se guarda
//   pin N 1|0    pone el pin N fijo a 3,3 V o 0 V para medirlo con el polímetro (deja de
//                enviar a esa tira hasta reiniciar)
//   probar N M   sin polímetro: con un cable del pin N al pin M (34 o 35, solo entrada), pone N
//                alto y bajo y lee M: dice si el pin N sigue funcionando
//   info         estado
// ---------------------------------------------------------------------------
static void solidColor(const char* name) {
  rl::Command c;
  c.fx = rl::Fx::Color;
  c.hasColor = rl::parseColor(name, c.color);
  c.zoneMask = rl::ALL_ZONES;
  engine.apply(c, millis());
  Serial.printf("Toda la tira: %s\n", name);
}

static bool serialCommand(char* line) {
  while (*line == ' ') ++line;
  if (*line == '{') return false;                       // JSON: comando normal
  int n = 0;
  if (!strcmp(line, "?") || !strcmp(line, "help") || !strcmp(line, "ayuda")) {
    Serial.println("Ordenes: khz 400|800 · fps N · pixels N · rojo|verde|azul|blanco|negro · "
                   "wifi off|on · tx bajo|medio|alto · pin N 1|0 · probar N M · info · v (registro). O un JSON como los de la app.");
    return true;
  }
  if (!strcmp(line, "info")) {
    Serial.printf("Potencia Wi-Fi: %s\n", txLevel == 2 ? "baja" : txLevel == 1 ? "media" : "alta");
    Serial.printf("Placa %s · %s · %d tiras · %d fps · tira a %s kHz · brillo %d\n", boardId,
                  wifiDisabled ? "Wi-Fi apagado" : (stationMode ? WiFi.localIP().toString().c_str()
                                                               : WiFi.softAPIP().toString().c_str()),
                  engine.stripCount(), framesPerSecond, slowStrips ? "400" : "800", engine.brightness());
    printLayout("ahora");
    return true;
  }
  if (sscanf(line, "khz %d", &n) == 1) {
    if (n != 400 && n != 800) {
      Serial.println("Usa khz 400 o khz 800");
      return true;
    }
    prefs.putUChar("khz", n == 400 ? 1 : 0);
    Serial.printf("Tira a %d kHz: guardado, reiniciando…\n", n);
    restartAt = millis() + 300;
    return true;
  }
  if (sscanf(line, "fps %d", &n) == 1) {
    framesPerSecond = (uint16_t)(n < 10 ? 10 : (n > 400 ? 400 : n));
    Serial.printf("%d fotogramas por segundo (hasta reiniciar)\n", framesPerSecond);
    return true;
  }
  if (sscanf(line, "pixels %d", &n) == 1) {
    rl::Command c;
    c.fx = rl::Fx::Layout;
    c.layoutCount = (uint8_t)engine.stripCount();
    for (int s = 0; s < c.layoutCount; ++s) {
      c.layout[s] = engine.layout()[s];
      c.layout[s].pixels = (uint16_t)(n < 1 ? 1 : (n > rl::MAX_PIXELS ? rl::MAX_PIXELS : n));
    }
    applyCommand(c, millis());
    Serial.println("Pon el mismo número en «Mis tiras…» de la app (si no, la app lo cambia al activar Luces)");
    return true;
  }
  if (!strcmp(line, "wifi off")) {
    wifiDisabled = true;
    udp.close();
    WiFi.disconnect(true);
    WiFi.mode(WIFI_OFF);
    Serial.println("Wi-Fi apagado (solo se puede mandar por aquí). «wifi on» lo vuelve a encender");
    return true;
  }
  if (!strcmp(line, "tx bajo") || !strcmp(line, "tx medio") || !strcmp(line, "tx alto")) {
    // Menos potencia = picos de consumo más pequeños (contra el «brownout» al encender el Wi-Fi).
    txLevel = !strcmp(line, "tx bajo") ? 2 : (!strcmp(line, "tx medio") ? 1 : 0);
    prefs.putUChar("txp", txLevel);
    applyTxPower();
    Serial.printf("Potencia Wi-Fi: %s (guardada)\n",
                  txLevel == 2 ? "baja (8,5 dBm)" : txLevel == 1 ? "media (13 dBm)" : "alta (19,5 dBm)");
    return true;
  }
  int pinNum = 0, level = 0;
  if (sscanf(line, "pin %d %d", &pinNum, &level) == 2) {
    // Comprobar si el pin del ESP32 sigue vivo (p. ej. tras un corto con los 12 V).
    if (!validPin((uint8_t)pinNum)) {
      Serial.println("Pin no válido (usa uno de los de las tiras: 4, 13, 14, 16-19, 21-23, 25-27, 32, 33)");
      return true;
    }
    pinMode(pinNum, OUTPUT);
    digitalWrite(pinNum, level ? HIGH : LOW);
    Serial.printf("Pin %d fijo a %s: mídelo entre ese pin y GND (debe dar ~%s V). Reinicia para volver a las luces\n",
                  pinNum, level ? "ALTO" : "BAJO", level ? "3,3" : "0");
    return true;
  }
  int readPin = 0;
  if (sscanf(line, "probar %d %d", &pinNum, &readPin) == 2) {
    if (!validPin((uint8_t)pinNum) || readPin < 0 || readPin > 39 || (readPin >= 6 && readPin <= 11) ||
        readPin == pinNum) {
      Serial.println("Uso: probar 26 34  (cable del pin 26 al 34; el 34 y el 35 solo leen, son seguros)");
      return true;
    }
    pinMode(readPin, INPUT);
    pinMode(pinNum, OUTPUT);
    int highs = 0, lows = 0;
    for (int k = 0; k < 10; ++k) {
      digitalWrite(pinNum, HIGH);
      delay(5);
      highs += digitalRead(readPin) == HIGH;
      digitalWrite(pinNum, LOW);
      delay(5);
      lows += digitalRead(readPin) == LOW;
    }
    bool ok = highs == 10 && lows == 10;
    Serial.printf("Pin %d → pin %d: alto %d/10, bajo %d/10 → %s\n", pinNum, readPin, highs, lows,
                  ok ? "EL PIN FUNCIONA" : (highs == 0 ? "EL PIN NO SUBE (dañado o cable mal puesto)"
                                                       : "RESPUESTA RARA (revisa el cable)"));
    Serial.println("Reinicia (botón EN) para volver a las luces");
    return true;
  }
  if (!strcmp(line, "wifi on")) {
    restartAt = millis() + 100;
    return true;
  }
  static const char* colors[] = {"rojo", "verde", "azul", "blanco", "negro", "red", "green", "blue", "white"};
  for (const char* c : colors)
    if (!strcmp(line, c)) {
      solidColor(c);
      return true;
    }
  return false;
}

void setup() {
  Serial.begin(115200);
  pinMode(STATUS_LED_PIN, OUTPUT);

  prefs.begin("rkbx", false);
  txLevel = prefs.getUChar("txp", 0);           // potencia del Wi-Fi (orden «tx» del monitor)
  loadLayout();                               // el último montaje enviado desde la app
  loadGeometry();                             // y dónde está cada tira en la sala
  loadGlobal();                               // y, con varias placas, qué zonas le tocan
  slowStrips = prefs.getUChar("khz", 0) == 1;  // velocidad de la tira (orden «khz» del monitor)
  createControllers();                        // un controlador por tira, con su pin
  // Intensidad máxima: la última enviada desde la app (en %), o BRIGHTNESS de config.h.
  uint8_t savedPct = prefs.getUChar("bright", 255);
  uint8_t savedFlash = prefs.getUChar("flashb", 100);
  setOutBrightness(savedPct <= 100 ? rl::brightnessFromPercent(savedPct) : BRIGHTNESS,
                   rl::brightnessFromPercent(savedFlash <= 100 ? savedFlash : 100));
#if LED_OUTPUT_BITBANG
  setupWire();
  Serial.println("Envío a las tiras: propio (sin interrupciones del Wi-Fi)");
#else
  FastLED.setMaxPowerInVoltsAndMilliamps(POWER_VOLTS, POWER_MAX_MILLIAMPS);
  FastLED.setDither(DISABLE_DITHER);          // sin parpadeo de tramado a alta tasa de refresco
  Serial.println("Envío a las tiras: FastLED (RMT)");
#endif
  for (int s = 0; s < rl::MAX_STRIPS; ++s) ledPtrs[s] = reinterpret_cast<rl::RGB*>(leds[s]);

  useLayout();
  commandQueue = xQueueCreate(32, sizeof(rl::Command));   // ~600 bytes por comando
  logQueue = xQueueCreate(32, sizeof(LogLine));

  bootAnimation();

  // Visto en real: «Brownout detector was triggered» al encender el Wi-Fi → la placa se reinicia
  // sin parar y no da tiempo a escribir en el monitor. Si el último reinicio fue por brownout:
  // potencia del Wi-Fi baja (guardada) y unos segundos antes de encenderlo para poder escribir
  // («wifi off», «tx …», «info»).
  if (esp_reset_reason() == ESP_RST_BROWNOUT) {
    txLevel = 2;
    prefs.putUChar("txp", txLevel);
    Serial.println("ATENCIÓN: la placa se reinició por falta de tensión (brownout).");
    Serial.println("Potencia del Wi-Fi puesta en baja. El Wi-Fi se enciende en 10 s:");
    Serial.println("escribe «wifi off» + Intro para arrancar sin Wi-Fi (y ver si así no se reinicia).");
    unsigned long until = millis() + 10000;
    while (millis() < until && !wifiDisabled) {
      readSerial();
      delay(20);
    }
  }
  if (!wifiDisabled) startNetwork();

  // Reposo hasta que llegue el primer comando: destellos suaves (como lights.idle en la app).
  rl::Command idle;
  idle.fx = rl::Fx::Twinkle;
  rl::parseColor("blanco", idle.color);
  idle.hasColor = true;
  rl::parseColor("azul", idle.color2);
  idle.hasColor2 = true;
  idle.density = 0.06f;
  engine.apply(idle, millis());
  Serial.println("Escribe «v» + Intro para cambiar el registro de comandos (nada / comandos / todo)");
  printLayout("al arrancar");
  Serial.println("Listo");
}

void loop() {
  static uint32_t lastFrameUs = 0, lastStats = 0, frames = 0;
  uint32_t now = millis();

  rl::Command c;
  while (xQueueReceive(commandQueue, &c, 0) == pdTRUE) applyCommand(c, now);
  readSerial();
  printLog();

  if (restartAt && (int32_t)(now - restartAt) >= 0) ESP.restart();   // pines nuevos o red
  if (!wifiDisabled) {
    checkOtherMaster(now);
    checkClient(now);
  }

  if (statusLedOffAt && (int32_t)(now - statusLedOffAt) >= 0) {
    digitalWrite(STATUS_LED_PIN, LOW);
    statusLedOffAt = 0;
  }

  uint32_t us = micros();
  if (us - lastFrameUs >= 1000000u / framesPerSecond) {
    lastFrameUs = us;
    engine.render(now, ledPtrs);
    showLeds();
    ++frames;
  }

  if (now - lastStats >= 10000) {
    Serial.printf("[%lus] paquetes %lu · inválidos %lu · perdidos %lu · %lu fps · sync %.1f BPM\n",
                  (unsigned long)(now / 1000), (unsigned long)packetsReceived,
                  (unsigned long)packetsInvalid, (unsigned long)packetsDropped,
                  (unsigned long)(frames * 1000 / (now - lastStats + 1)), engine.lastSyncBpm());
    frames = 0;
    lastStats = now;
  }
}
