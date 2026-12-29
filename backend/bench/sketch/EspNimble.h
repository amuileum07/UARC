#pragma once
// NimBLE-Arduino, versions 1 and 2, on the same simulated Bluetooth.
#include "EspBluetooth.h"

inline const bool uarcNimble = [] {
  uarc::ble.nimble = true;
  uarc::ble.mtu = 255;
  return true;
}();
using NimBLEDevice = BLEDevice;
using NimBLEServer = BLEServer;
using NimBLEService = BLEService;
using NimBLECharacteristic = BLECharacteristic;
using NimBLEDescriptor = BLEDescriptor;
using NimBLE2904 = BLE2904;
using NimBLEAdvertising = BLEAdvertising;
using NimBLEAdvertisementData = BLEAdvertisementData;
using NimBLEAdvertisedDevice = BLEAdvertisedDevice;
using NimBLEAdvertisedDeviceCallbacks = BLEAdvertisedDeviceCallbacks;
using NimBLEScan = BLEScan;
using NimBLEScanCallbacks = BLEAdvertisedDeviceCallbacks;
using NimBLEScanResults = BLEScanResults;
using NimBLEClient = BLEClient;
using NimBLEClientCallbacks = BLEClientCallbacks;
using NimBLERemoteService = BLERemoteService;
using NimBLERemoteCharacteristic = BLERemoteCharacteristic;
using NimBLEServerCallbacks = BLEServerCallbacks;
using NimBLECharacteristicCallbacks = BLECharacteristicCallbacks;
using NimBLEUUID = BLEUUID;
using NimBLEAddress = BLEAddress;
