const AUTO_SYNC_INTERVAL_MS = 5 * 60 * 1000;
const MAX_TREND_POINTS = 12;
const MSG_NETWORK = "서버와 연결할 수 없습니다. 서버가 켜져 있는지 확인해 주세요.";
const MSG_LOAD_FAILED = "날씨 데이터를 불러오지 못했어요.";
const MSG_NEED_SYNC = "먼저 데이터 동기화를 실행해 주세요.";
const SOURCE_LABEL_KMA = "Korea Meteorological Administration (KMA)";
const SOURCE_LABEL_DEMO = "데모 데이터";
const SOURCE_LABEL_CACHE = "저장된 기록 (기상청 연결 실패)";

/** 서버가 준 source 값을 화면에 보여 줄 출처 이름으로 바꿉니다. 데모와 캐시 데이터는 KMA 실데이터로 표시하지 않습니다. */
function sourceLabel(source) {
  if (source === "demo") {
    return SOURCE_LABEL_DEMO;
  }
  if (source === "cache") {
    return SOURCE_LABEL_CACHE;
  }
  return SOURCE_LABEL_KMA;
}

const trendHistory = [];
let latestWeather = null;
const logList = document.getElementById("log-list");

/** 에이전트 로그 패널에 한 줄을 추가합니다. 서버 문자열은 textContent로만 넣습니다. */
function appendLog(level, message) {
  const item = document.createElement("li");
  item.className = `log-line log-${level}`;

  const time = document.createElement("span");
  time.className = "log-time";
  time.textContent = new Date().toLocaleTimeString("ko-KR", { hour12: false });

  const text = document.createElement("span");
  text.textContent = message;

  item.append(time, text);
  logList.append(item);
  logList.scrollTop = logList.scrollHeight;
}

/** 서버의 /api/weather 를 호출하는 유일한 함수입니다. 서버가 기상청 값을 DB에 저장한 뒤 돌려줍니다. 실패하면 사용자용 메시지로 오류를 던집니다. */
async function fetchWeather() {
  let response;
  try {
    response = await fetch("/api/weather", { headers: { Accept: "application/json" } });
  } catch (networkError) {
    throw new Error(MSG_NETWORK);
  }

  if (!response.ok) {
    let message = MSG_LOAD_FAILED;
    try {
      const body = await response.json();
      if (typeof body.detail === "string") {
        message = body.detail;
      }
    } catch (parseError) {
      // 본문이 JSON이 아니면 기본 문구를 그대로 씁니다.
    }
    throw new Error(message);
  }
  return response.json();
}

/** 버튼의 비활성화 상태를 켜고 끕니다. */
function setButtonBusy(button, isBusy) {
  button.disabled = isBusy;
}

/** 강수형태 코드(PTY)에 맞는 아이콘을 돌려줍니다. 알 수 없는 코드는 기본 아이콘을 씁니다. */
function conditionIcon(precipitationCode) {
  const icons = { "0": "☀️", "1": "🌧️", "2": "🌨️", "3": "❄️", "5": "🌦️", "6": "🌨️", "7": "🌬️" };
  return icons[precipitationCode] || "🌤️";
}

/** 받은 날씨 데이터를 상단 카드, 트렌드, 출처 문구에 그립니다. */
function renderWeather(weather) {
  latestWeather = weather;
  document.getElementById("stat-temperature").textContent = `${weather.temperature.toFixed(1)}°C`;
  // 캐시 응답에는 습도와 풍속이 없으므로(null) 대시(-)로 보여 줍니다.
  document.getElementById("stat-humidity").textContent =
    weather.humidity == null ? "-" : `${Math.round(weather.humidity)}%`;
  document.getElementById("stat-wind").textContent =
    weather.wind_speed == null ? "-" : `${weather.wind_speed.toFixed(1)} m/s`;
  document.getElementById("stat-condition").textContent = `${conditionIcon(weather.precipitation_code)} ${weather.condition}`;
  document.getElementById("weather-meta").textContent =
    `${weather.location} · 관측 기준 ${weather.observed_at}`;
  document.getElementById("source-note").textContent =
    weather.source === "demo"
      ? "데이터 출처: 데모 데이터 (KMA_SERVICE_KEY를 설정하면 기상청 실데이터를 사용합니다)"
      : weather.source === "cache"
        ? `데이터 출처: ${SOURCE_LABEL_CACHE} · 관측 시각 ${weather.observed_at}`
        : `데이터 출처: ${SOURCE_LABEL_KMA}`;

  // 같은 관측 시각은 추세선에 한 번만 찍습니다(캐시 값이 반복되어도 점이 겹치지 않게).
  const lastPoint = trendHistory[trendHistory.length - 1];
  if (!lastPoint || lastPoint.time !== weather.observed_at) {
    trendHistory.push({ time: weather.observed_at, temperature: weather.temperature });
  }
  if (trendHistory.length > MAX_TREND_POINTS) {
    trendHistory.shift();
  }
  drawTrend();
}

/** 온도 기록으로 SVG 추세선을 그립니다. 숫자 좌표만 써서 HTML 삽입 위험이 없습니다. */
function drawTrend() {
  const chart = document.getElementById("trend-chart");
  const emptyNote = document.getElementById("trend-empty");
  const line = document.getElementById("trend-line");
  const dotGroup = document.getElementById("trend-dots");

  if (trendHistory.length < 2) {
    chart.hidden = true;
    emptyNote.hidden = false;
    return;
  }
  chart.hidden = false;
  emptyNote.hidden = true;

  const padding = 24;
  const width = 600;
  const height = 220;
  const temps = trendHistory.map((point) => point.temperature);
  const minTemp = Math.min(...temps) - 1;
  const maxTemp = Math.max(...temps) + 1;
  const stepX = (width - padding * 2) / (trendHistory.length - 1);

  const coordinates = trendHistory.map((point, index) => {
    const x = padding + stepX * index;
    const ratio = (point.temperature - minTemp) / (maxTemp - minTemp);
    const y = height - padding - ratio * (height - padding * 2);
    return { x, y };
  });

  line.setAttribute("points", coordinates.map((c) => `${c.x.toFixed(1)},${c.y.toFixed(1)}`).join(" "));
  dotGroup.replaceChildren(
    ...coordinates.map((c) => {
      const dot = document.createElementNS("http://www.w3.org/2000/svg", "circle");
      dot.setAttribute("cx", c.x.toFixed(1));
      dot.setAttribute("cy", c.y.toFixed(1));
      dot.setAttribute("r", "4");
      dot.setAttribute("fill", "#C98F2E");
      return dot;
    })
  );
}

/** 데이터 동기화 버튼: 서버에서 최신 날씨를 받아 화면과 로그를 갱신합니다. */
async function syncWeatherData() {
  const button = document.getElementById("btn-sync");
  setButtonBusy(button, true);
  appendLog("info", "기상 데이터 동기화를 시작합니다.");
  try {
    const weather = await fetchWeather();
    renderWeather(weather);
    const level = weather.source === "kma" ? "ok" : "warn";
    appendLog(level, `동기화 완료: ${weather.temperature.toFixed(1)}°C, ${weather.condition} (${sourceLabel(weather.source)})`);
  } catch (error) {
    appendLog("error", `동기화 실패: ${error.message}`);
  } finally {
    setButtonBusy(button, false);
  }
}

/** 리포트 생성 버튼: 지금까지 받은 데이터로 요약 리포트를 만듭니다. */
function generateReport() {
  const button = document.getElementById("btn-report");
  const output = document.getElementById("report-output");
  setButtonBusy(button, true);
  try {
    if (!latestWeather) {
      appendLog("warn", MSG_NEED_SYNC);
      output.hidden = true;
      return;
    }
    const temps = trendHistory.map((point) => point.temperature);
    const average = temps.reduce((sum, value) => sum + value, 0) / temps.length;
    const lines = [
      "[myAISky 날씨 리포트]",
      `지역: ${latestWeather.location}`,
      `관측 기준: ${latestWeather.observed_at}`,
      `현재 기온: ${latestWeather.temperature.toFixed(1)}°C`,
      `습도: ${latestWeather.humidity == null ? "-" : `${Math.round(latestWeather.humidity)}%`} / 풍속: ${latestWeather.wind_speed == null ? "-" : `${latestWeather.wind_speed.toFixed(1)} m/s`}`,
      `강수 상태: ${latestWeather.condition}`,
      `최근 ${temps.length}회 평균 기온: ${average.toFixed(1)}°C`,
      `데이터 출처: ${sourceLabel(latestWeather.source)}`,
    ];
    output.textContent = lines.join("\n");
    output.hidden = false;
    appendLog("ok", "리포트를 생성했습니다.");
  } finally {
    setButtonBusy(button, false);
  }
}

document.getElementById("btn-sync").addEventListener("click", syncWeatherData);
document.getElementById("btn-report").addEventListener("click", generateReport);

appendLog("info", "myAISky 에이전트가 대기 중입니다.");
syncWeatherData();
setInterval(syncWeatherData, AUTO_SYNC_INTERVAL_MS);
