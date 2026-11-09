// Heading estimator. Paper eq. (10):
//   dtheta = alpha * (wz - bg_hat) * dt + (1 - alpha) * dtheta_enc
// Phase 1 has no encoders, so alpha = 1 (pure gyro). The rover phase passes the encoder
// increment dtheta_enc = (dsR - dsL) / b and a blend factor alpha < 1.
#pragma once
#include <Arduino.h>

class HeadingEstimator {
public:
  void reset(float thetaDeg = 0) { theta_ = thetaDeg; }
  void setBias(float biasDps) { bias_ = biasDps; }
  float bias() const { return bias_; }
  float thetaDeg() const { return theta_; }

  void update(float wzDps, float dt, float dthetaEncDeg = 0, float alpha = 1.0f) {
    theta_ += alpha * (wzDps - bias_) * dt + (1.0f - alpha) * dthetaEncDeg;
    while (theta_ > 180.0f) theta_ -= 360.0f;
    while (theta_ <= -180.0f) theta_ += 360.0f;
  }

private:
  float theta_ = 0;
  float bias_ = 0;
};

struct Vec3 {
  float x = 0, y = 0, z = 0;
  float dot(const Vec3 &o) const { return x * o.x + y * o.y + z * o.z; }
  float norm() const { return sqrtf(dot(*this)); }
  Vec3 operator-(const Vec3 &o) const { return {x - o.x, y - o.y, z - o.z}; }
  Vec3 scaled(float k) const { return {x * k, y * k, z * k}; }
};

// Running mean / variance (Welford) for gyro-bias estimation while standing still.
class RunningStats {
public:
  void clear() { n_ = 0; mean_ = 0; m2_ = 0; }
  void add(float x) {
    n_++;
    float d = x - mean_;
    mean_ += d / n_;
    m2_ += d * (x - mean_);
  }
  uint32_t count() const { return n_; }
  float mean() const { return mean_; }
  float sd() const { return n_ > 1 ? sqrtf(m2_ / (n_ - 1)) : 0; }

private:
  uint32_t n_ = 0;
  float mean_ = 0, m2_ = 0;
};
