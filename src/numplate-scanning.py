import wiringpi
import time
import subprocess
import os
import signal
from threading import Thread, Event, Lock
import smbus2
import struct
import curses
import urllib.request
import urllib.parse
from pygame import mixer

# Pin definitions (WiringPi numbering)
TRIG1 = 7 # GPIO7 for ultrasonic sensor 1 trigger
ECHO1 = 8 # GPIO8 for ultrasonic sensor 1 echo
TRIG2 = 15 # GPIO0 for ultrasonic sensor 2 trigger
ECHO2 = 16 # GPIO1 for ultrasonic sensor 2 echo
LED = 9 # GPIO9 for status LED
LOW_LIGHT_LED = 6 # GPIO12 for low light indicator LED

# Stepper motor pins (WiringPi numbering)
STEPPER_PINS = [2, 3, 4, 5] # IN1, IN2, IN3, IN4 on ULN2003 driver

# Threshold distance (in cm)
WARNING_DISTANCE = 10

# Light threshold (in lux)
LOW_LIGHT_THRESHOLD = 100

# Alarm sound file
ALARM_SOUND = "/home/orangepi/alarm2.wav"

# Sensor settings
BME280_ADDRESS = 0x77 # BMP280/BME280 I2C address
BH1750_ADDRESS = 0x23 # BH1750 I2C address
I2C_BUS = 0 # I2C bus number (0 for older Pi, 1 for newer)

# ThingSpeak settings
THINGSPEAK_API_KEY = "3KIXYOXGV0USY5Q9" # Replace with your ThingSpeak API key
THINGSPEAK_URL = "https://api.thingspeak.com/update"
THINGSPEAK_UPDATE_INTERVAL = 15 # Update ThingSpeak every 15 seconds

# Stepper motor sequence (8-step for smoother operation)
STEP_SEQUENCE = [
    [1, 0, 0, 1],
    [1, 0, 0, 0],
    [1, 1, 0, 0],
    [0, 1, 0, 0],
    [0, 1, 1, 0],
    [0, 0, 1, 0],
    [0, 0, 1, 1],
    [0, 0, 0, 1]
]

class SystemState:
    def __init__(self):
        self.mode_lock = Lock()
        self.current_mode = "sensors"
        self.last_switch = time.time()
        self.switch_interval = 3 # seconds

    def get_mode(self):
        with self.mode_lock:
            return self.current_mode

class ThingSpeakUploader:
    def __init__(self):
        self.last_upload_time = 0
        self.api_key = THINGSPEAK_API_KEY
        self.url = THINGSPEAK_URL

    def upload_data(self, temp, press, light, dist1, dist2):
        """Upload sensor data to ThingSpeak"""
        try:
            params = {
                'api_key': self.api_key,
                'field1': temp,
                'field2': press,
                'field3': light,
                'field4': dist1,
                'field5': dist2
            }

            # Convert None values to 0 for ThingSpeak
            for key, value in params.items():
                if value is None and key.startswith('field'):
                    params[key] = 0

            query_string = urllib.parse.urlencode(params)
            full_url = f"{self.url}?{query_string}"

            with urllib.request.urlopen(full_url, timeout=10) as response:
                return response.read().decode()

        except Exception as e:
            print(f"Error uploading to ThingSpeak: {str(e)}")
            return None

class AlarmPlayer:
    def __init__(self):
        self.process = None
        self.stop_event = Event()
        self.thread = None
        self.mixer_initialized = False

        try:
            mixer.init()
            self.alarm_sound = mixer.Sound(ALARM_SOUND)
            self.mixer_initialized = True
        except Exception as e:
            print(f"Could not initialize audio mixer: {str(e)}")
            self.mixer_initialized = False

    def play_alarm(self):
        """Play the alarm sound in a loop"""
        if not self.mixer_initialized:
            return

        while not self.stop_event.is_set():
            try:
                self.alarm_sound.play(-1) # Loop continuously

                while not self.stop_event.is_set():
                    time.sleep(0.1)
                    if not self.alarm_sound.get_num_channels():
                        break

                self.alarm_sound.stop()

            except Exception as e:
                print(f"Error in alarm player: {str(e)}")
                time.sleep(0.1)

    def start(self):
        """Start the alarm in a separate thread"""
        if not self.thread or not self.thread.is_alive():
            self.stop_event.clear()
            self.thread = Thread(target=self.play_alarm)
            self.thread.daemon = True
            self.thread.start()

    def stop(self):
        """Stop the alarm"""
        self.stop_event.set()
        if self.mixer_initialized:
            try:
                self.alarm_sound.stop()
            except:
                pass
        if self.thread:
            self.thread.join(timeout=0.5)
            self.thread = None

class LEDBlinker:
    def __init__(self, pin):
        self.stop_event = Event()
        self.thread = None
        self.pin = pin

    def start(self):
        """Start blinking the LED"""
        if not self.thread or not self.thread.is_alive():
            self.stop_event.clear()
            self.thread = Thread(target=self._blink)
            self.thread.daemon = True
            self.thread.start()

    def stop(self):
        """Stop blinking the LED"""
        self.stop_event.set()
        wiringpi.digitalWrite(self.pin, wiringpi.LOW)

    def _blink(self):
        """Internal blink method"""
        while not self.stop_event.is_set():
            wiringpi.digitalWrite(self.pin, wiringpi.HIGH)
            time.sleep(0.1)
            wiringpi.digitalWrite(self.pin, wiringpi.LOW)
            time.sleep(0.1)

class BME280:
    def __init__(self, bus, address):
        self.bus = bus
        self.address = address
        self.calibration_params = self._load_calibration_params()

    def _load_calibration_params(self):
        """Load calibration parameters from sensor"""
        dig = {}
        dig['T1'] = self._read_unsigned_short(0x88)
        dig['T2'] = self._read_signed_short(0x8A)
        dig['T3'] = self._read_signed_short(0x8C)
        dig['P1'] = self._read_unsigned_short(0x8E)
        dig['P2'] = self._read_signed_short(0x90)
        dig['P3'] = self._read_signed_short(0x92)
        dig['P4'] = self._read_signed_short(0x94)
        dig['P5'] = self._read_signed_short(0x96)
        dig['P6'] = self._read_signed_short(0x98)
        dig['P7'] = self._read_signed_short(0x9A)
        dig['P8'] = self._read_signed_short(0x9C)
        dig['P9'] = self._read_signed_short(0x9E)
        return dig

    def _read_unsigned_short(self, register):
        data = self.bus.read_i2c_block_data(self.address, register, 2)
        return data[0] + (data[1] << 8)

    def _read_signed_short(self, register):
        data = self.bus.read_i2c_block_data(self.address, register, 2)
        value = data[0] + (data[1] << 8)
        return value if value < 32768 else value - 65536

    def read_data(self):
        data = self.bus.read_i2c_block_data(self.address, 0xF7, 8)
        adc_p = ((data[0] << 16) | (data[1] << 8) | data[2]) >> 4
        adc_t = ((data[3] << 16) | (data[4] << 8) | data[5]) >> 4
        dig = self.calibration_params
        var1 = ((adc_t) / 16384.0 - (dig['T1']) / 1024.0) * (dig['T2'])
        var2 = (((adc_t) / 131072.0 - (dig['T1']) / 8192.0) * ((adc_t)/131072.0 - (dig['T1'])/8192.0) * (dig['T3']))
        t_fine = (var1 + var2)
        temperature = (var1 + var2) / 5120.0
        var1 = (t_fine / 2.0) - 64000.0
        var2 = var1 * var1 * (dig['P6']) / 32768.0
        var2 = var2 + var1 * (dig['P5']) * 2.0
        var2 = (var2 / 4.0) + ((dig['P4']) * 65536.0)
        var1 = ((dig['P3']) * var1 * var1 / 524288.0 + (dig['P2']) * var1) / 524288.0
        var1 = (1.0 + var1 / 32768.0) * (dig['P1'])
        if var1 == 0:
            pressure = 0
        else:
            pressure = 1048576.0 - adc_p
            pressure = (pressure - (var2 / 4096.0)) * 6250.0 / var1
            var1 = (dig['P9']) * pressure * pressure / 2147483648.0
            var2 = pressure * (dig['P8']) / 32768.0
            pressure = pressure + (var1 + var2 + (dig['P7'])) / 16.0
        return temperature, pressure

class BH1750:
    def __init__(self, bus, address):
        self.bus = bus
        self.address = address

    def read_light(self):
        self.bus.write_byte(self.address, 0x10)
        time.sleep(0.12)
        data = self.bus.read_i2c_block_data(self.address, 0x00, 2)
        light_level = (data[0] << 8) | data[1]
        light_level = light_level / 1.2
        return light_level

def get_distance(trig_pin, echo_pin):
    wiringpi.digitalWrite(trig_pin, wiringpi.HIGH)
    time.sleep(0.00001)
    wiringpi.digitalWrite(trig_pin, wiringpi.LOW)
    timeout = time.time() + 0.1
    while wiringpi.digitalRead(echo_pin) == 0:
        if time.time() > timeout:
            return None
    pulse_start = time.time()
    while wiringpi.digitalRead(echo_pin) == 1:
        if time.time() > timeout:
            return None
    pulse_end = time.time()
    distance = (pulse_end - pulse_start) * 17150
    return distance

def rotate_stepper(degrees, direction=1):
    steps = int((512 * abs(degrees)) / 360)
    step_delay = 0.002
    for _ in range(steps):
        for step in (STEP_SEQUENCE if direction > 0 else reversed(STEP_SEQUENCE)):
            for pin in range(4):
                wiringpi.digitalWrite(STEPPER_PINS[pin], step[pin])
            time.sleep(step_delay)
    for pin in STEPPER_PINS:
        wiringpi.digitalWrite(pin, wiringpi.LOW)

def init_display():
    stdscr = curses.initscr()
    curses.noecho()
    curses.cbreak()
    stdscr.keypad(True)
    stdscr.nodelay(True)
    return stdscr

def display_data(stdscr, temp, press, light, dist1, dist2, obstacle_warning=False, low_light=False):
    stdscr.clear()
    stdscr.addstr(0, 0, "Environmental Monitoring System", curses.A_BOLD)
    stdscr.addstr(1, 0, "=============================")
    stdscr.addstr(4, 0, "Environmental Sensors:")
    stdscr.addstr(5, 0, "----------------------")
    stdscr.addstr(6, 0, f"Temperature: {temp:.1f}°C" if temp is not None else "Temperature: --.-°C")
    stdscr.addstr(7, 0, f"Pressure: {press:.1f} hPa" if press is not None else "Pressure: --.- hPa")
    light_text = f"Light Level: {light:.1f} lux" if light is not None else "Light Level: --.- lux"
    if low_light:
        stdscr.addstr(8, 0, light_text + " (LOW LIGHT)", curses.A_BOLD | curses.A_BLINK)
    else:
        stdscr.addstr(8, 0, light_text)
    stdscr.addstr(10, 0, "Ultrasonic Sensors:")
    stdscr.addstr(11, 0, "-------------------")
    stdscr.addstr(12, 0, f"Sensor 1: {dist1:.1f} cm" if dist1 is not None else "Sensor 1: Error")
    stdscr.addstr(13, 0, f"Sensor 2: {dist2:.1f} cm" if dist2 is not None else "Sensor 2: Error")
    stdscr.addstr(15, 0, "System Status:")
    stdscr.addstr(16, 0, "--------------")
    if obstacle_warning:
        stdscr.addstr(17, 0, "WARNING! Obstacle detected!", curses.A_BLINK | curses.A_BOLD)
    elif low_light:
        stdscr.addstr(17, 0, "WARNING! Low light detected!", curses.A_BOLD)
    else:
        stdscr.addstr(17, 0, "Normal operation")
    stdscr.addstr(19, 0, "ThingSpeak: Active" if THINGSPEAK_API_KEY != "YOUR_API_KEY" else "ThingSpeak: Not configured")
    stdscr.addstr(21, 0, "Press 'q' to quit")
    stdscr.refresh()

def main():
    wiringpi.wiringPiSetup()
    wiringpi.pinMode(TRIG1, wiringpi.OUTPUT)
    wiringpi.pinMode(ECHO1, wiringpi.INPUT)
    wiringpi.pinMode(TRIG2, wiringpi.OUTPUT)
    wiringpi.pinMode(ECHO2, wiringpi.INPUT)
    wiringpi.pinMode(LED, wiringpi.OUTPUT)
    wiringpi.pinMode(LOW_LIGHT_LED, wiringpi.OUTPUT)
    for pin in STEPPER_PINS:
        wiringpi.pinMode(pin, wiringpi.OUTPUT)
        wiringpi.digitalWrite(pin, wiringpi.LOW)
    wiringpi.digitalWrite(TRIG1, wiringpi.LOW)
    wiringpi.digitalWrite(TRIG2, wiringpi.LOW)
    wiringpi.digitalWrite(LED, wiringpi.LOW)
    wiringpi.digitalWrite(LOW_LIGHT_LED, wiringpi.LOW)
    bus = smbus2.SMBus(I2C_BUS)
    try:
        system_state = SystemState()
        alarm_player = AlarmPlayer()
        obstacle_led = LEDBlinker(LED)
        bme280 = BME280(bus, BME280_ADDRESS)
        bh1750 = BH1750(bus, BH1750_ADDRESS)
        thingspeak = ThingSpeakUploader()
        stdscr = init_display()
        env_update_interval = 1.0
        last_env_update = 0
        last_thingspeak_update = 0
        temperature = None
        pressure = None
        light_level = None
        distance1 = None
        distance2 = None
        obstacle_warning = False
        low_light = False
        stepper_position = 0
        while True:
            current_time = time.time()
            distance1 = get_distance(TRIG1, ECHO1)
            distance2 = get_distance(TRIG2, ECHO2)
            if current_time - last_env_update >= env_update_interval:
                try:
                    temperature, pressure = bme280.read_data()
                    light_level = bh1750.read_light()
                    last_env_update = current_time
                    if light_level is not None:
                        if light_level < LOW_LIGHT_THRESHOLD:
                            low_light = True
                            wiringpi.digitalWrite(LOW_LIGHT_LED, wiringpi.HIGH)
                        else:
                            low_light = False
                            wiringpi.digitalWrite(LOW_LIGHT_LED, wiringpi.LOW)
                except Exception as e:
                    pass
            if (distance1 is not None and distance1 < WARNING_DISTANCE) or \
               (distance2 is not None and distance2 < WARNING_DISTANCE):
                if not obstacle_warning:
                    obstacle_warning = True
                    obstacle_led.start()
                    alarm_player.start()
                if stepper_position != 180:
                    rotate_stepper(180, 1)
                    stepper_position = 180
            else:
                if obstacle_warning:
                    obstacle_warning = False
                    obstacle_led.stop()
                    alarm_player.stop()
                if stepper_position != 0:
                    rotate_stepper(180, -1)
                    stepper_position = 0
            if current_time - last_thingspeak_update >= THINGSPEAK_UPDATE_INTERVAL:
                thingspeak.upload_data(temperature, pressure, light_level, distance1, distance2)
                last_thingspeak_update = current_time
            display_data(stdscr, temperature, pressure, light_level, distance1, distance2, obstacle_warning, low_light)
            if stdscr.getch() == ord('q'):
                break
            time.sleep(0.05)
    finally:
        curses.nocbreak()
        stdscr.keypad(False)
        curses.echo()
        curses.endwin()
        obstacle_led.stop()
        alarm_player.stop()
        bus.close()
        wiringpi.digitalWrite(LOW_LIGHT_LED, wiringpi.LOW)
        if 'stepper_position' in locals() and stepper_position != 0:
            rotate_stepper(stepper_position, -1)
        for pin in [TRIG1, ECHO1, TRIG2, ECHO2, LED, LOW_LIGHT_LED] + STEPPER_PINS:
            wiringpi.pinMode(pin, wiringpi.INPUT)

if __name__ == "__main__":
    main()