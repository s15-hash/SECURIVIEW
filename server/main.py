import cv2
import asyncio
import websockets
import json
import datetime
import os
from dotenv import load_dotenv
from ultralytics import YOLO
from ollama import AsyncClient
# 사용자가 작성한 상태 분석기 클래스 (파일명이 state_analyzer.py라고 가정)
from detectors.state_analyzer import StateAnalyzer 

# ==========================================
# 1. 설정 및 전역 변수
# ==========================================
load_dotenv()
VLM_MODEL = "qwen3-vl:4b"  # Ollama에 설치된 모델명
YOLO_MODEL_PATH = "yolov8s.pt" # 인식률 향상을 위해 Small 모델 사용
RPI_STREAM_URL = os.getenv("RPI_STREAM_URL", "tcp://127.0.0.1:8888")

# AI 분석 결과 초기 상태
current_summary = "특이사항 없음"
is_generating_summary = False
prev_state = "NORMAL"
connected_clients = set()

# 모델 및 분석기 로드
model = YOLO(YOLO_MODEL_PATH)
analyzer = StateAnalyzer()

# ==========================================
# 2. 핵심 로직: AI 상황 분석 및 요약 (백그라운드 실행)
# ==========================================
async def generate_vlm_summary(frame_bytes, alert_state):
    global current_summary, is_generating_summary
    
    is_generating_summary = True
    
    # [중요] 감지된 '그 순간'의 정보를 박제
    now = datetime.datetime.now()
    det_time_log = now.strftime("%H:%M:%S")
    det_time_ai = now.strftime("%Y년 %m월 %d일 %H시 %M분")
    
    # 웹 화면에 먼저 분석 중임을 표시
    current_summary = f"({alert_state}) 이미지 분석 및 신고 내용 요약 중..."
    print(f"\n👉 [AI 분석 시작] {alert_state} ({det_time_log})")

    # 프롬프트: 출동 요청(현재)과 신고 기록(과거)을 엄격히 구분
    prompt = f"""
    당신은 CCTV 관제 요원입니다. '{alert_state}' 상황을 분석하여 다음 두 가지를 각각 작성하세요.
    내용에는 일시({det_time_ai}), 장소(배경으로 추정되는 실내/공원/도로 등), 대상 성별, 옷 색상, 현재 상태가 포함되어야 합니다.

    [출동요청]: 상황실에 보고하며 현장 출동을 요청하는 긴급 멘트. 
       (형식: "~상황입니다. 빠른 출동 바랍니다.")
    [신고기록]: 신고가 완료되었음을 시스템에 저장하는 기록 멘트. 
       (형식: "~상황이라서 (112 또는 119)에 신고를 완료했습니다.")

    답변은 반드시 위 두 가지 형식을 모두 포함해야 합니다.
    """
    
    try:
        response = await AsyncClient().generate(
            model=VLM_MODEL,
            prompt=prompt,
            images=[frame_bytes]
        )
        
        raw_text = response['response']
        
        # 답변 파싱 ([신고기록]을 기준으로 분리)
        if "[신고기록]" in raw_text:
            parts = raw_text.split("[신고기록]")
            dispatch = parts[0].replace("[출동요청]", "").strip()
            history = parts[1].strip()
            
            # 웹으로 보낼 최종 데이터 객체
            current_summary = {
                "dispatch": dispatch,
                "history": history,
                "det_time": det_time_log,
                "det_state": alert_state
            }
        else:
            current_summary = raw_text # 파싱 실패 시 원문 전송
            
        print(f"✅ [AI 분석 완료] {det_time_log} 건 처리 성공")
        
        # 완성된 결과가 웹에 기록될 수 있도록 최소 5초간 상태 유지
        await asyncio.sleep(5)

    except Exception as e:
        print(f"❌ [AI 에러] {e}")
        current_summary = f"분석 에러: {e}"
        await asyncio.sleep(3)
    finally:
        is_generating_summary = False

# ==========================================
# 3. 웹소켓 핸들러 (브라우저 연결 관리)
# ==========================================
async def handler(websocket):
    connected_clients.add(websocket)
    print(f"📡 웹 연결 성공 (현재 접속자: {len(connected_clients)}명)")
    try:
        await websocket.wait_closed()
    finally:
        connected_clients.remove(websocket)
        print(f"🔌 웹 연결 종료 (남은 접속자: {len(connected_clients)}명)")

async def send_to_clients(data):
    if connected_clients:
        await asyncio.gather(*[client.send(data) for client in connected_clients], return_exceptions=True)

# ==========================================
# 4. 메인 루프: 영상 수신 및 객체 탐지
# ==========================================
async def main():
    global prev_state, current_summary, is_generating_summary
    
    # 웹소켓 서버 실행 (8765 포트)
    start_server = websockets.serve(handler, "0.0.0.0", 8765)
    await start_server
    print(f"🚀 CCTV 서버 가동 중... (포트: 8765)")

    # 라즈베리 파이 스트림 연결
    # cap = cv2.VideoCapture(RPI_STREAM_URL)
    cap = cv2.VideoCapture(0) # 테스트용 윈도우 웹캠
    normal_counter = 0

    while True:
        ret, frame = cap.read()
        if not ret:
            await asyncio.sleep(0.01)
            continue

        # YOLO 추론
        results = model(frame, classes=[0], verbose=False)[0]
        person_boxes = []
        for box in results.boxes:
            x1, y1, x2, y2 = map(int, box.xyxy[0])
            conf = float(box.conf[0])
            person_boxes.append((x1, y1, x2, y2, conf))
            cv2.rectangle(frame, (x1, y1), (x2, y2), (0, 255, 0), 2)

        # 현재 상태 분석 (쓰러짐 여부 등)
        state = analyzer.analyze(frame, person_boxes)

        # 영상 인코딩 (Hex 문자열로 변환하여 전송)
        _, buffer = cv2.imencode('.jpg', frame)
        frame_hex = buffer.tobytes().hex()

        # [핵심] 상황별 트리거 및 초기화 로직
        alert_states = ["FALL DETECTED", "ABNORMAL", "NO ACTIVITY", "INTRUSION"]
        
        if state in alert_states:
            normal_counter = 0 # 이상 상태 시 카운터 리셋
            # 상태가 변했고, 현재 요약 중이 아닐 때만 AI 호출
            if state != prev_state and not is_generating_summary:
                asyncio.create_task(generate_vlm_summary(buffer.tobytes(), state))
        else:
            # 정상 상태일 때
            if not is_generating_summary:
                normal_counter += 1
                # 약 50프레임 이상 계속 정상일 때만 화면 요약 초기화
                if normal_counter > 50:
                    current_summary = "특이사항 없음"
                    normal_counter = 50

        prev_state = state

        # 웹으로 전송할 JSON 데이터
        data = json.dumps({
            "state": state,
            "summary": current_summary,
            "frame": frame_hex
        })
        
        await send_to_clients(data)
        await asyncio.sleep(0.01)

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\n👋 서버를 종료합니다.")