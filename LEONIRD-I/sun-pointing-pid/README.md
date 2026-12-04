# LEONIRD-I sun-pointing PID controller and power estimates

Simulation of a 1U CubeSat with 5 magnetorquers (+x, -x, +y, -y, -z) and no reaction wheels:
wait after deployment, detumble with B-dot, then point the solar panels at the Sun with a PID controller.

## How to run
Needs the GenADCS library: https://github.com/nscheuer/Generalized_ADCS
Set up its virtual environment, activate it, then from this folder:

```
python leonard_mission.py
```

## Files
| File | What it does |
|---|---|
| `leonard_mission.py` | main script: builds the satellite and orbit and runs the mission |
| `leonard_controller.py` | PID pointing controller and the detumble/pointing mode switch |
| `settings.py` | all the numbers |
| `solar_power.py` | solar panel power and battery |
| `report.py` | printed results and graphs |

## Things to know
- Values marked `[PLACEHOLDER]` in `settings.py` are guesses (mass, inertia, coils, panels, battery).
- The controller is given the true attitude and spin: there is no estimator yet.
- Pointing spikes are reduced but not gone.
- `station_altitude` in `settings.py` still needs checking (only used for ground station pointing).
