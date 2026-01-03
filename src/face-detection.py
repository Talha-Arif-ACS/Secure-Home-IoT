import cv2
import os
import time
import numpy as np
from datetime import datetime
import pickle
import subprocess
import shutil
from sklearn.neighbors import KNeighborsClassifier
import wiringpi

# --- Hardware Configuration (from unlockdoor.py) ---
IN1, IN2, IN3, IN4 = 3, 4, 6, 9

def setup_hardware():
    wiringpi.wiringPiSetup()
    for pin in [IN1, IN2, IN3, IN4]:
        wiringpi.pinMode(pin, 1)
        wiringpi.digitalWrite(pin, 0)

# Half-step sequence for stepper motor
step_sequence = [
    [1, 0, 0, 0],
    [1, 1, 0, 0],
    [0, 1, 0, 0],
    [0, 1, 1, 0],
    [0, 0, 1, 0],
    [0, 0, 1, 1],
    [0, 0, 0, 1],
    [1, 0, 0, 1]
]

def step_motor(steps, delay=0.002):
    for _ in range(steps):
        for step in step_sequence:
            wiringpi.digitalWrite(IN1, step[0])
            wiringpi.digitalWrite(IN2, step[1])
            wiringpi.digitalWrite(IN3, step[2])
            wiringpi.digitalWrite(IN4, step[3])
            time.sleep(delay)

def stop_motor():
    for pin in [IN1, IN2, IN3, IN4]:
        wiringpi.digitalWrite(pin, 0)

# --- AI Logic (FaceRecognitionSystem) ---
class FaceRecognitionSystem:
    def __init__(self, cascade_file="models/haarcascade_frontalface_default.xml", output_dir="detected_faces"):
        if not os.path.exists(output_dir):
            os.makedirs(output_dir)
        self.output_dir = output_dir

        if not os.path.isfile(cascade_file):
            cascade_path = cv2.data.haarcascades + 'haarcascade_frontalface_default.xml'
            if os.path.isfile(cascade_path):
                cascade_file = cascade_path
            else:
                raise FileNotFoundError(f"Face cascade file not found: {cascade_file}")

        self.face_cascade = cv2.CascadeClassifier(cascade_file)
        if self.face_cascade.empty():
            raise RuntimeError("Failed to load face cascade classifier")

        self.face_classifier = None
        self.labels_dict = {}
        self.labels_dict_reverse = {}
        self.models_dir = "models"
        if not os.path.exists(self.models_dir):
            os.makedirs(self.models_dir)

        self.face_recognizer_model = os.path.join(self.models_dir, "face_recognizer.pkl")
        self.video_capture = None
        print("Face recognition system initialized successfully")

    def clear_dataset(self):
        dataset_path = os.path.join(self.output_dir, "dataset")
        if os.path.exists(dataset_path):
            shutil.rmtree(dataset_path)
        os.makedirs(dataset_path, exist_ok=True)
        if os.path.exists(self.face_recognizer_model):
            os.remove(self.face_recognizer_model)
        self.labels_dict = {}
        self.labels_dict_reverse = {}

    def initialize_camera(self, camera_index=1):
        self.close_camera()
        os.environ["OPENCV_VIDEOIO_PRIORITY_MSMF"] = "0"
        self.video_capture = cv2.VideoCapture(camera_index)
        if not self.video_capture.isOpened():
            self.video_capture = cv2.VideoCapture(0)
        if not self.video_capture.isOpened():
            raise RuntimeError("Could not open webcam.")
        for _ in range(5):
            ret, _ = self.video_capture.read()
            time.sleep(0.1)
        return True

    def close_camera(self):
        if hasattr(self, 'video_capture') and self.video_capture is not None:
            if self.video_capture.isOpened():
                self.video_capture.release()
            self.video_capture = None

    def create_dataset(self, person_name, num_samples=20):
        person_dir = os.path.join(self.output_dir, "dataset", person_name)
        if not os.path.exists(person_dir):
            os.makedirs(person_dir)
        if self.video_capture is None or not self.video_capture.isOpened():
            self.initialize_camera(1)

        sample_count, frame_count, max_frames = 0, 0, 300
        while sample_count < num_samples and frame_count < max_frames:
            ret, frame = self.video_capture.read()
            if not ret: break
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            faces = self.face_cascade.detectMultiScale(gray, 1.1, 5, minSize=(30, 30))
            if len(faces) == 1:
                (x, y, w, h) = faces[0]
                timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                filepath = os.path.join(person_dir, f"{person_name}_{timestamp}_{sample_count}.jpg")
                face_img = frame[y:y+h, x:x+w]
                cv2.imwrite(filepath, face_img)
                face_gray = cv2.cvtColor(face_img, cv2.COLOR_BGR2GRAY)
                face_gray_resized = cv2.resize(face_gray, (100, 100))
                cv2.imwrite(os.path.join(person_dir, f"{person_name}_train_{sample_count}.jpg"), face_gray_resized)
                sample_count += 1
                time.sleep(0.3)
            frame_count += 1
        if sample_count > 0:
            self.train_face_recognizer()
            return True
        return False

    def extract_face_features(self, face_image):
        face_resized = cv2.resize(face_image, (100, 100))
        if len(face_resized.shape) > 2:
            face_resized = cv2.cvtColor(face_resized, cv2.COLOR_BGR2GRAY)
        return cv2.equalizeHist(face_resized)

    def train_face_recognizer(self):
        dataset_path = os.path.join(self.output_dir, "dataset")
        face_samples, labels, label_counter = [], [], 0
        for person_name in os.listdir(dataset_path):
            person_dir = os.path.join(dataset_path, person_name)
            if not os.path.isdir(person_dir): continue
            if person_name not in self.labels_dict:
                self.labels_dict[person_name] = label_counter
                self.labels_dict_reverse[label_counter] = person_name
                label_counter += 1
            person_label = self.labels_dict[person_name]
            for filename in os.listdir(person_dir):
                if filename.endswith(".jpg") and "train" in filename:
                    face_img = cv2.imread(os.path.join(person_dir, filename), cv2.IMREAD_GRAYSCALE)
                    if face_img is not None:
                        face_samples.append(face_img)
                        labels.append(person_label)
        X_reshaped = np.array(face_samples).reshape(len(face_samples), -1)
        self.face_classifier = KNeighborsClassifier(n_neighbors=5)
        self.face_classifier.fit(X_reshaped, np.array(labels))
        with open(self.face_recognizer_model, 'wb') as model_file:
            pickle.dump((self.face_classifier, self.labels_dict, self.labels_dict_reverse), model_file)
        return True

    def load_face_recognizer(self):
        if not os.path.exists(self.face_recognizer_model): return False
        try:
            with open(self.face_recognizer_model, 'rb') as model_file:
                self.face_classifier, self.labels_dict, self.labels_dict_reverse = pickle.load(model_file)
            return True
        except: return False

    def recognize_face(self, face_image):
        if self.face_classifier is None:
            if not self.load_face_recognizer(): return "Unknown", 0
        face_features = self.extract_face_features(face_image).flatten().reshape(1, -1)
        label = self.face_classifier.predict(face_features)[0]
        distances = self.face_classifier.kneighbors(face_features, n_neighbors=1)[0][0][0]
        confidence = max(0, 100 * (1 - distances / 8000))
        return self.labels_dict_reverse.get(label, "Unknown"), confidence

    def real_time_recognition(self, authorized_user="Me", confidence_threshold=30):
        if not self.load_face_recognizer(): return
        self.initialize_camera(1)
        min_detections, detection_counter, user_recognized = 3, 0, False
        try:
            while not user_recognized:
                ret, frame = self.video_capture.read()
                if not ret: break
                gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
                faces = self.face_cascade.detectMultiScale(gray, 1.1, 5, minSize=(30, 30))
                for (x, y, w, h) in faces:
                    person_name, confidence = self.recognize_face(frame[y:y+h, x:x+w])
                    if person_name == authorized_user and confidence >= confidence_threshold:
                        detection_counter += 1
                    else:
                        detection_counter = 0
                    if detection_counter >= min_detections:
                        user_recognized = True
                        break
            if user_recognized:
                print(f"User Authorized: {authorized_user}")
                try:
                    subprocess.run(["python", "spin.py"], check=True)
                except:
                    print("spin.py not found, running local motor logic")
                    step_motor(512)
        finally:
            self.close_camera()
            stop_motor()

def main():
    setup_hardware()
    try:
        detector = FaceRecognitionSystem()
        while True:
            print("\n1. Add user\n2. Start recognition\n3. Exit")
            choice = input("Choice: ")
            if choice == '1':
                name = input("Name: ")
                detector.create_dataset(name)
            elif choice == '2':
                if detector.load_face_recognizer():
                    user = detector.labels_dict_reverse.get(0, "Me")
                    detector.real_time_recognition(authorized_user=user)
            elif choice == '3':
                break
    except Exception as e:
        print(f"Error: {e}")

if __name__ == "__main__":
    main()