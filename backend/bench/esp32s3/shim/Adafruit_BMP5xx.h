#pragma once
enum { BMP5XX_OVERSAMPLING_2X, BMP5XX_OVERSAMPLING_16X, BMP5XX_IIR_FILTER_COEFF_3,
       BMP5XX_ODR_50_HZ, BMP5XX_POWERMODE_NORMAL };
struct Adafruit_BMP5xx {
  float temperature = 25, pressure = 0;
  template<class Bus> bool begin(int, Bus *) {
#ifdef UARC_OFFLINE
    if (frame.flags & NO_BARO) return false;
#endif
    return true;
  }
  void setTemperatureOversampling(int) {}
  void setPressureOversampling(int) {}
  void setIIRFilterCoeff(int) {}
  void setOutputDataRate(int) {}
  void setPowerMode(int) {}
  void enablePressure(bool) {}
  bool performReading() {
#ifdef UARC_OFFLINE
    if (frame.flags & NO_BARO) return false;
#endif
    pressure = frame.pressure_pa * 0.01f;
    return true;
  }
};
