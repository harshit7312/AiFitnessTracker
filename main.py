import csv
from datetime import datetime, timedelta
import importlib
import math
import time
import cv2
import mediapipe as mp
import os

pyttsx3 = None
if importlib.util.find_spec("pyttsx3") is not None:
    pyttsx3 = importlib.import_module("pyttsx3")

engine = None
if pyttsx3:
    engine = pyttsx3.init()
    engine.setProperty('rate', 170)
    engine.setProperty('volume', 1.0)

# FIX: was os.path.exists("") which is always False -> wiped your CSV every run.
if not os.path.exists("workout_history.csv"):
    with open("workout_history.csv", "w", newline="") as file:
        writer = csv.writer(file)
        writer.writerow([
            "Date",
            "Duration",
            "Pushups",
            "Squats",
            "Calories"
        ])

best_pushups = 0
best_squats = 0
total_workouts = 0
total_calories = 0.0
workout_dates = []
weekly_pushups = 0
weekly_squats = 0
weekly_calories = 0.0

try:
    with open("workout_history.csv", "r") as file:
        reader = csv.DictReader(file)
        for row in reader:
            best_pushups = max(best_pushups, int(row["Pushups"]))
            weekly_pushups = max(weekly_pushups, int(row["Pushups"]))
            best_squats = max(best_squats, int(row["Squats"]))
            weekly_squats = max(weekly_squats, int(row["Squats"]))
            total_calories += float(row["Calories"])
            weekly_calories += float(row["Calories"])
            total_workouts += 1
            try:
                workout_dates.append(datetime.strptime(row["Date"], "%Y-%m-%d %H:%M"))
            except ValueError:
                pass
except:
    pass


def calculate_streak(dates):
    unique_dates = sorted({d.date() for d in dates})
    streak = 0
    expected_date = None
    for date in reversed(unique_dates):
        if expected_date is None:
            expected_date = date
            streak = 1
        elif date == expected_date - timedelta(days=1):
            streak += 1
            expected_date = date
        else:
            break
    return streak

streak = calculate_streak(workout_dates)


def show_last_workout():
    try:
        with open("workout_history.csv", "r") as file:
            rows = list(csv.reader(file))

            if len(rows) > 1:
                last = rows[-1]

                print("\n===== LAST WORKOUT =====")
                print("Date:", last[0])
                print("Duration:", last[1])
                print("Pushups:", last[2])
                print("Squats:", last[3])
                print("Calories:", last[4])

    except:
        print("No workout history found")

# 1. Initialize MediaPipe Pose AI
mp_pose = mp.solutions.pose
pose = mp_pose.Pose(
    min_detection_confidence=0.7,
    min_tracking_confidence=0.7
)
mp_drawing = mp.solutions.drawing_utils


def calculate_angle(a, b, c):
    ax, ay = a
    bx, by = b
    cx, cy = c

    angle = math.degrees(
        math.atan2(cy - by, cx - bx) -
        math.atan2(ay - by, ax - bx)
    )

    if angle < 0:
        angle += 360

    if angle > 180:
        angle = 360 - angle

    return angle


# 2. Turn on the Webcam (0 is usually the default laptop camera)
cap = cv2.VideoCapture(0)
cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1400)
cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 900)
cv2.namedWindow("AI Fitness Trainer", cv2.WINDOW_NORMAL)
cv2.resizeWindow("AI Fitness Trainer", 1800, 950)

# FIX: this is the canvas size everything is drawn on/relative to.
# Your webcam often ignores cap.set() and hands back a different native
# resolution (e.g. 640x480). Drawing the dashboard at fixed pixel
# coordinates BEFORE resizing meant rows below the camera's real height
# got clipped off and never made it into the final frame. Now we resize
# to this fixed size FIRST, then draw everything on that, so the layout
# is identical no matter what resolution the camera actually gives us.
CANVAS_WIDTH = 1800
CANVAS_HEIGHT = 950

print("Opening webcam... Press 'q' on your keyboard to quit.")

# Counter variables
counter = 0
goal_pushups = 20
stage = None
squat_counter = 0
squat_stage = None
start_time = time.time()


# NOTE: best_pushups / best_squats / total_workouts are NOT reset here.
# They keep the values loaded from workout_history.csv above.


def speak(text):
    if engine:
        engine.say(text)
        engine.runAndWait()


goal_announced = False

coach_message = "Get Ready"
last_coach_message = ""

while cap.isOpened():
    ret, frame = cap.read()

    # FIX: check ret BEFORE using frame (flip(None,...) used to crash here).
    if not ret:
        print("Failed to grab frame.")
        break

    frame = cv2.flip(frame, 1)

    # FIX (core bug): resize to the fixed canvas FIRST, before any drawing
    # or pose processing. Everything below now operates on a frame that is
    # always exactly CANVAS_WIDTH x CANVAS_HEIGHT, so the dashboard panel,
    # text rows, and skeleton overlay are always fully visible and aligned,
    # regardless of the webcam's actual native resolution.
    frame = cv2.resize(frame, (CANVAS_WIDTH, CANVAS_HEIGHT))

    elapsed_time = int(time.time() - start_time)
    minutes = elapsed_time // 60
    seconds = elapsed_time % 60
    timer_text = f"Time: {minutes:02d}:{seconds:02d}"
    calories = round((counter * 0.5) + (squat_counter * 0.7), 1)
    form_score = 100
    remaining = max(0, goal_pushups - counter)
    knee_angle = 0  # default so "feedback" check below never crashes
    feedback = "Get in frame"
    daily_goal = 50
    goal_percent = min(100, int((counter + squat_counter) / daily_goal * 100))
    recommendation = "Pushups"

    if counter > 20:
        recommendation = "Squats"

    if squat_counter > 20:
        recommendation = "Plank"

    rank = "Beginner"

    if counter >= 20:
        rank = "Intermediate"

    if counter >= 50:
        rank = "Advanced"

    if counter >= 100:
        rank = "Elite"

    # 3. Convert the (now-resized) frame to RGB (MediaPipe requires RGB)
    rgb_frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)

    # 4. Process the frame with the AI
    results = pose.process(rgb_frame)

    # 5. Draw the skeletal landmarks on the original frame
    if results.pose_landmarks:
        mp_drawing.draw_landmarks(
            frame,
            results.pose_landmarks,
            mp_pose.POSE_CONNECTIONS
        )
        landmarks = results.pose_landmarks.landmark

        # LEFT ARM POINTS
        shoulder = [
            landmarks[mp_pose.PoseLandmark.LEFT_SHOULDER.value].x,
            landmarks[mp_pose.PoseLandmark.LEFT_SHOULDER.value].y
        ]
        elbow = [
            landmarks[mp_pose.PoseLandmark.LEFT_ELBOW.value].x,
            landmarks[mp_pose.PoseLandmark.LEFT_ELBOW.value].y
        ]
        wrist = [
            landmarks[mp_pose.PoseLandmark.LEFT_WRIST.value].x,
            landmarks[mp_pose.PoseLandmark.LEFT_WRIST.value].y
        ]
        angle = calculate_angle(shoulder, elbow, wrist)

        # Push-up counting logic
        if angle > 165:
            if stage == "down":
                counter += 1
                if counter % 10 == 0:
                    speak(f"{counter} pushups completed")
            stage = "up"
        elif angle < 90:
            stage = "down"

        # RIGHT LEG POINTS
        hip = [
            landmarks[mp_pose.PoseLandmark.RIGHT_HIP.value].x,
            landmarks[mp_pose.PoseLandmark.RIGHT_HIP.value].y
        ]
        knee = [
            landmarks[mp_pose.PoseLandmark.RIGHT_KNEE.value].x,
            landmarks[mp_pose.PoseLandmark.RIGHT_KNEE.value].y
        ]
        ankle = [
            landmarks[mp_pose.PoseLandmark.RIGHT_ANKLE.value].x,
            landmarks[mp_pose.PoseLandmark.RIGHT_ANKLE.value].y
        ]
        knee_angle = calculate_angle(hip, knee, ankle)

        if knee_angle < 50:
            form_score = 85
        elif knee_angle < 70:
            form_score = 95

        # Squat logic
        if knee_angle > 165:
            squat_stage = "up"
        if knee_angle < 90 and squat_stage == "up":
            squat_stage = "down"
            squat_counter += 1
            print("Squats:", squat_counter)

        feedback = "Go Lower" if knee_angle > 140 else "Good Form"


        if form_score >= 95:
            coach_message = "Excellent Form"
        elif form_score >= 80:
            coach_message = "Good Form"
        elif form_score >= 60:
            coach_message = "Go Lower"
    else:
        coach_message = "Improve Technique"

    if coach_message != last_coach_message:
        speak(coach_message)
    last_coach_message = coach_message

    # ---------------- Dashboard ----------------
    cv2.rectangle(frame, (10, 10), (550, 1000), (40, 40, 40), -1)
    cv2.rectangle(frame, (10, 10), (550, 1000), (0, 255, 0), 2)

    cv2.putText(frame,
            "AI FITNESS TRAINER",
            (20, 50),
            cv2.FONT_HERSHEY_SIMPLEX,
            1,
            (0,255,0),
            3)

    

    cv2.putText(frame, f'Pushups: {counter}', (20, 80),
                cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 255, 0), 2)
    cv2.putText(frame, f'Squats: {squat_counter}', (20, 120),
                cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 255, 0), 2)
    # FIX: label clarified — this was always squat_stage, mislabeled "Stage"
    cv2.putText(frame, f'Pushup Stage: {stage}  |  Squat Stage: {squat_stage}', (20, 160),
                cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 255), 2)
    cv2.putText(frame, timer_text, (20, 200),
                cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 255, 255), 2)
    cv2.putText(frame, f'Calories: {calories}', (20, 230),
                cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 165, 255), 2)

    status = "Workout Active"
    cv2.putText(frame, f"Status: {status}", (20, 265),
                cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 255, 0), 2)
    cv2.putText(frame, "Mode: Full Body", (20, 290),
                cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 255, 0), 2)

    # Progress bar
    cv2.rectangle(frame, (20, 320), (320, 350), (100, 100, 100), -1)
    total_reps = counter + squat_counter
    goal = 20
    progress = min(total_reps / goal, 1.0)
    cv2.rectangle(frame, (20, 320), (20 + int(300 * progress), 350), (0, 255, 0), -1)
    cv2.putText(frame, f"Progress: {int(progress * 100)}%", (20, 375),
                cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2)

    cv2.putText(frame, f"Form Score: {form_score}/100", (20, 410),
                cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2)
    cv2.putText(frame, f"Goal: {goal_pushups} Pushups", (20, 440),
                cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2)
    cv2.putText(frame, f"Remaining: {remaining}", (20, 470),
                cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 255), 2)
    cv2.putText(frame, f"Best Pushups: {best_pushups}", (20, 500),
                cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2)
    cv2.putText(frame, f"Best Squats: {best_squats}", (20, 530),
                cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2)
    cv2.putText(frame, f"Workouts: {total_workouts}", (20, 560),
                cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2)
    cv2.putText(frame, f"Total Calories: {round(total_calories, 1)}", (20, 590),
                cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2)
    cv2.putText(frame, f"Streak: {streak} Days", (20, 650),
                cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 255), 2)
    cv2.putText(frame, f"Daily Goal: {goal_percent}%", (20, 680),
                cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2)
    cv2.putText(frame, f"Next: {recommendation}", (20, 710),
                cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 0), 2)
    cv2.putText(frame, f"Rank: {rank}", (20, 740),
                cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 215, 0), 2)
    cv2.putText(frame, f"Feedback: {feedback}", (20, 770),
                cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 255), 2)
    
    cv2.putText(frame,
            f"Coach: {coach_message}",
            (20, 900),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.7,
            (0,255,255),
            2)

    if counter >= goal_pushups:

     cv2.putText(frame,
                "GOAL COMPLETED!",
                (600,80),
                cv2.FONT_HERSHEY_SIMPLEX,
                1.2,
                (0,255,0),
                4)

    if not goal_announced:
        speak("Goal achieved. Excellent work.")
        goal_announced = True

    # FIX: no second resize needed anymore — frame is already CANVAS_WIDTH x
    # CANVAS_HEIGHT from the top of the loop, so nothing gets stretched twice.
    cv2.imshow("AI Fitness Trainer", frame)

    if cv2.waitKey(1) & 0xFF == ord('q'):
       break


print("\n===== Workout Summary =====")
print(f"Duration: {timer_text}")
print(f"Pushups: {counter}")
print(f"Squats: {squat_counter}")
print(f"Calories Burned: {calories} kcal")
print("===========================")

cap.release()
cv2.destroyAllWindows()

workout_date = datetime.now().strftime("%Y-%m-%d %H:%M")
with open("workout_history.csv", "a", newline="") as file:
    writer = csv.writer(file)
    writer.writerow([
        workout_date,
        timer_text,
        counter,
        squat_counter,
        calories
    ])
    show_last_workout()
    print("Workout Saved Successfully!")