"""Make the laptop a fixed BLE beacon (Windows only).

Windows does not let apps advertise a custom device name, so the beacon is identified by
manufacturer data instead: company ID 0xFFFF (reserved for testing) + the ASCII tag "SROVER".
The ESP32 matches that (BLE_TARGET_MFG in firmware/esp32_link/config.h).
"""
import logging

COMPANY_ID = 0xFFFF
TAG = b"SROVER"

log = logging.getLogger("bridge")


class LaptopBeacon:
    def __init__(self):
        self.publisher = None

    def start(self):
        try:
            from winrt.windows.devices.bluetooth.advertisement import (
                BluetoothLEAdvertisementPublisher, BluetoothLEManufacturerData)
            from winrt.windows.storage.streams import DataWriter
        except ImportError:
            log.warning("BLE beacon off: pip install winrt-Windows.Devices.Bluetooth.Advertisement "
                        "winrt-Windows.Storage.Streams")
            return False
        writer = DataWriter()
        writer.write_bytes(TAG)
        data = BluetoothLEManufacturerData()
        data.company_id = COMPANY_ID
        data.data = writer.detach_buffer()
        self.publisher = BluetoothLEAdvertisementPublisher()
        self.publisher.advertisement.manufacturer_data.append(data)
        try:
            self.publisher.start()
        except OSError as e:   # Bluetooth switched off, or adapter busy
            log.warning("BLE beacon could not start (%s). Is Bluetooth on?", e)
            self.publisher = None
            return False
        return True

    def status(self):
        if not self.publisher:
            return "off"
        names = ["created", "waiting", "started", "stopping", "stopped", "aborted"]
        s = int(self.publisher.status)
        return names[s] if 0 <= s < len(names) else str(s)

    def stop(self):
        if self.publisher:
            self.publisher.stop()
            self.publisher = None
