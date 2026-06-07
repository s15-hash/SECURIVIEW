// web/app.js
const ws = new WebSocket("ws://127.0.0.1:8765");

const statusText = document.getElementById("status");
const alertMsg = document.getElementById("alert-msg"); // 📌 이 줄이 누락되어 에러가 났었습니다.
const summaryText = document.getElementById("summary-text");
const historyList = document.getElementById("history-list");
const video = document.getElementById("video");

const stateMapping = {
    "IDLE": { text: "대기 중 (사람 없음)", color: "#6c757d", alert: "" },
    "NORMAL": { text: "정상", color: "#28a745", alert: "" },
    "FALL DETECTED": { text: "🚨 쓰러짐 감지 🚨", color: "#dc3545", alert: "119 신고 연결 중..." },
    "NO ACTIVITY": { text: "🚨 장시간 무동작 🚨", color: "#fd7e14", alert: "119 신고 연결 중..." },
    "ABNORMAL": { text: "🚨 비정상 행동 🚨", color: "#dc3545", alert: "112 신고 연결 중..." },
    "INTRUSION": { text: "🚨 침입 감지 🚨", color: "#dc3545", alert: "112 신고 연결 중..." }
};

let lastLoggedSummary = "";

ws.onopen = () => {
    console.log("✅ 서버와 연결되었습니다.");
    statusText.innerText = "연결됨 - 대기 중";
};

// [app.js 내 ws.onmessage 내부 수정]
ws.onmessage = (event) => {
    try {
        const data = JSON.parse(event.data);
    
        // 1. 상단 상태 UI 업데이트
        const stateInfo = stateMapping[data.state] || { text: data.state, color: "#000", alert: "" };
        statusText.innerText = stateInfo.text;
        statusText.style.color = stateInfo.color;
        if (alertMsg) alertMsg.innerText = stateInfo.alert;

        // 2. 영상 업데이트
        if (data.frame) {
            video.src = "data:image/jpeg;base64," + hexToBase64(data.frame);
        }

        // 3. 상황 요약 및 로그 처리 (분리 보관)
        const sum = data.summary;
        if (sum && typeof sum === 'object' && sum.dispatch && sum.history) {
            
            // 📌 현재 상황 박스 업데이트
            summaryText.innerText = sum.dispatch;

            // 📌 신고 내역 리스트 업데이트 (중복 방지)
            if (sum.history !== lastLoggedSummary) {
                const empty = document.getElementById("empty-log");
                if (empty) empty.remove();

                const logState = stateMapping[sum.det_state]?.text || sum.det_state;
                const li = document.createElement("li");
                
                // 신고 기록 멘트만 깔끔하게 저장
                li.innerHTML = `<span class="time-badge">[${sum.det_time}] ${logState}</span><br>${sum.history}`;
                historyList.prepend(li);
                
                lastLoggedSummary = sum.history;
            }
        } else if (typeof sum === 'string') {
            // "분석 중..." 메시지 표시
            summaryText.innerText = sum;
        }

    } catch (e) {
        console.error("데이터 처리 오류:", e);
    }
};

ws.onerror = (err) => {
    console.error("웹소켓 에러 발생:", err);
    statusText.innerText = "서버 연결 오류!";
};

function hexToBase64(hex) {
    if (!hex) return "";
    let binary = "";
    for (let i = 0; i < hex.length; i += 2) {
        binary += String.fromCharCode(parseInt(hex.substr(i, 2), 16));
    }
    return btoa(binary);
}