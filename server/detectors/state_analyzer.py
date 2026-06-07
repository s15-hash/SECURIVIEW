import cv2

class StateAnalyzer:
    def __init__(self):
        self.prev_gray = None
        
        # 지속 시간 카운터 설정
        self.inactivity_counter = 0
        self.abnormal_counter = 0  # 새로 추가된 비정상 카운터
        
        # 움직임 판단 기준치 (픽셀 개수 기준)
        # 전체 640x480 해상도는 약 30만 픽셀입니다.
        self.motion_threshold = 500       # 500픽셀 미만 변화 시 무동작으로 간주
        self.abnormal_threshold = 15000   # 15000픽셀 이상 변화 시 격렬한 움직임으로 간주

    def analyze(self, frame, person_boxes):
        # 1. 사람이 없는 경우 IDLE 상태 반환
        if not person_boxes:
            self.prev_gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            self.inactivity_counter = 0
            self.abnormal_counter = 0 # 사람이 없으면 카운터 초기화
            return "IDLE"

        state = "NORMAL"
        frame_h, frame_w = frame.shape[:2]
        fall_detected = False

        # 2. 바운딩 박스 분석 (반신 및 오작동 필터링)
        for box in person_boxes:
            x1, y1, x2, y2, conf = box
            w = x2 - x1
            h = y2 - y1

            if conf < 0.4:
                continue

            margin = 15
            is_edge = (x1 < margin or y1 < margin or x2 > frame_w - margin or y2 > frame_h - margin)

            if not is_edge:
                aspect_ratio = h / w if w != 0 else 0
                if aspect_ratio < 1.0:
                    fall_detected = True

        # 3. 노이즈를 필터링한 움직임 계산 로직
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        motion = 0
        
        if self.prev_gray is not None:
            # 프레임 간 픽셀 차이 계산
            diff = cv2.absdiff(self.prev_gray, gray)
            
            # 차이가 25 이상인 픽셀만 흰색(255)으로 만들고 나머지는 검은색(0) 처리 (노이즈 제거)
            _, thresh = cv2.threshold(diff, 25, 255, cv2.THRESH_BINARY)
            
            # 유의미하게 변한 픽셀의 개수를 카운트
            motion = cv2.countNonZero(thresh)
        
        self.prev_gray = gray

        # 4. 최종 상태 결정 (지속 시간 카운터 적용)
        
        # [비정상 움직임 로직]
        if motion > self.abnormal_threshold:
            self.abnormal_counter += 1
            self.inactivity_counter = 0 # 격렬한 움직임이 있으면 무동작 카운터 초기화
        else:
            self.abnormal_counter = 0

        # [무동작 로직]
        if motion < self.motion_threshold:
            self.inactivity_counter += 1
        elif motion <= self.abnormal_threshold: # 정상적인 움직임일 경우 카운터 초기화
            self.inactivity_counter = 0

        # 상태 판정 적용
        if self.abnormal_counter > 15: # 약 0.5초~1초간 격렬한 움직임 지속 시
            state = "ABNORMAL"
        elif self.inactivity_counter > 50: # 일정 시간 움직임 없을 시
            state = "NO ACTIVITY"

        # 쓰러짐 감지가 우선순위가 가장 높음
        if fall_detected:
            state = "FALL DETECTED"

        return state