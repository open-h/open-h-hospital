<!--
Open-H-Hospital Dataset README Template (v1.0)
Please fill out this template and include it as README.md in the ./meta directory of your LeRobot dataset.
This file helps others understand the context and details of your contribution.
-->

# [Dataset Name] - README

---

## 📋 At a Glance

*Provide a one-sentence summary of your dataset.*

**Example:** *Teleoperated runs of a quadruped robot delivering specimen boxes between the wards and the laboratory of a working hospital.*

---

## 📖 Dataset Overview

*Briefly describe the purpose and content of this dataset. What key skills or scenarios does it demonstrate?*

**Example:** *This dataset contains 15 hours of an autonomous mobile robot delivering medications and supplies between departments, across three floors and two elevators, during normal hospital operations. It includes successful runs, failures, and recovery attempts (blocked corridors, closed doors) to provide a robust dataset for training navigation policies and world models.*

| | |
| :--- | :--- |
| **Total Hours** | `[Number]` |
| **Total Trajectories** | `[Number]` |
| **Track** | `[ ] Track A: Hospital Robotics Data` `[ ] Track B: Hospital Workflow Data` |
| **Collection Tier** | `[ ] Real World` (actual hospital operations; "Clinical" in Track B) `[ ] Staged` (laboratory or mock hospital) `[ ] Simulation` |
| **License** | OpenMDW-1.1 |
| **Version** | `[e.g., 1.0]` |

---

## 🎯 Tasks & Domain

### Domain

*Select the primary domain for this dataset.*

- [ ] **Logistics & Delivery** (medications, supplies, lab specimens)
- [ ] **Restocking, Material Handling & Room Turnover**
- [ ] **Nursing Support** (patient transport, bedside support)
- [ ] **Cleaning & Disinfection** (incl. waste handling)
- [ ] **Mobile Radiology / X-ray Positioning**
- [ ] **Hospital Workflow Video** (Track B)
- [ ] **Other Hospital Robotics** (Please specify: `[Your Domain]`)

### Demonstrated Skills

*List the primary skills or procedures demonstrated in this dataset.*

***Example:***
- Corridor navigation and elevator rides
- Door opening
- Picking up and handing over a supply bin
- ...

---

## 🔬 Data Collection Details

### Collection Method

*How was the data collected?*

- [ ] **Human Teleoperation**
- [ ] **Programmatic/State-Machine**
- [ ] **AI Policy / Autonomous**
- [ ] **Other** (Please specify: `[Your Method]`)

### Operator Details

| | Description |
| :--- | :--- |
| **Operator Count** | `[Number of unique people who collected data]` |
| **Operator Skill Level** | `[ ] Expert (e.g., Trained Robot Operator, Clinical Staff)` <br> `[ ] Intermediate (e.g., Trained Researcher)` <br> `[ ] Novice (e.g., ML Researcher with minimal experience)` <br> `[ ] N/A` |
| **Collection Period** | From `[YYYY-MM-DD]` to `[YYYY-MM-DD]` |

### Recovery Demonstrations

*Does this dataset include examples of recovering from failure?*

- [ ] **Yes**
- [ ] **No**

**If yes, please briefly describe the recovery process:**

*Example: For 250 demonstrations, demonstrations are initialized from a failed grasp of a supply bin, the operator re-orients the gripper and attempts to grasp the bin again from a different angle.*

---

## 💡 Diversity Dimensions

*Check all dimensions that were intentionally varied during data collection.*

- [ ] **Camera Position / Angle**
- [ ] **Lighting Conditions**
- [ ] **Target Object** (e.g., different supply bins, trays, carts, specimen containers)
- [ ] **Spatial Layout** (e.g., different routes, floors, wards and room layouts)
- [ ] **People and Traffic** (e.g., empty and busy corridors, shift changes)
- [ ] **Robot Embodiment** (if multiple robots were used)
- [ ] **Task Execution** (e.g., different techniques for the same task)
- [ ] **Background / Scene**
- [ ] **Other** (Please specify: `[Your Dimension]`)

*If you checked any of the above please briefly elaborate below.*

**Example:** We recorded on four days, at different times of day, on routes through three floors. Corridor traffic ranged from empty (early morning) to busy (shift change). The robot towed an empty cart on half of the runs and a loaded cart on the other half.

---

## 🛠️ Equipment & Setup

### Robotic Platform(s)

*List the primary robot(s) used.*

- **Robot 1:** `[e.g., Unitree Go2W, quadruped with wheels]`
- **Robot 2:** `[If applicable]`

### Sensors & Cameras

*List the sensors and cameras used. Specify model names where possible. (Add and remove rows as needed)*

| Type | Model/Details |
| :--- | :--- |
| **Primary Camera(s)** | `[e.g., 4x fisheye cameras (front / back / left / right), 640x480 @ 15fps]` |
| **Room/3rd Person Camera** | `[e.g., Logitech C920, 1920x1080 @ 30fps]` |
| **Force/Torque Sensor** | `[e.g., ATI Nano25]` |
| **LiDAR** | `[e.g., Livox Mid-360, 10 Hz]` |
| **IMU** | `[e.g., built-in, 200 Hz]` |
| **Depth Camera** | `[e.g., Intel RealSense D435]` |
| **Other** | `[Specify]` |

*Camera intrinsics (encouraged for calibrated optical cameras) are stored as a static file, `meta/calibration/camera_intrinsics.json`, keyed by camera feature name. State whether you provide them:* `[e.g., pinhole intrinsics for observation.images.room and observation.images.wrist in meta/calibration/camera_intrinsics.json]`

*Robot description (URDF, USD, DH parameters or equivalent) and mounting transforms of cameras and LiDAR, as files under `meta/`:* `[e.g., meta/robot/go2w.urdf, meta/calibration/camera_extrinsics.json]`

---

## 🏥 Site & Environment

*Where was the data collected? For mobile robots, describe the venue the robot moved through. Do not name patients or staff.*

| | Description |
| :--- | :--- |
| **Site(s)** | `[e.g., one hospital laboratory building; or a mock ward in a research lab]` |
| **Areas Covered** | `[e.g., corridors, elevators, specimen reception, two wards]` |
| **Floors** | `[Number]` |
| **Crowd Level** | `[ ] Empty` `[ ] Light` `[ ] Busy` `[ ] Mixed` |
| **Towed / Carried Equipment** | `[e.g., supply cart, specimen box, none]` |
| **Doors / Elevators** | `[e.g., automatic doors, two elevators ridden with staff]` |
| **Coordinate Frames** | `[e.g., one map frame per session and floor; poses of different sessions are not in a shared frame]` |

*Venue maps and raw LiDAR scans, if provided, are stored inside the dataset under `meta/maps/` and `meta/lidar_scans/` (see "Venue Maps" in the contribution guide). State what you provide:* `[e.g., 3D point-cloud map and 2D occupancy map per floor, segments.json, raw scans at 10 Hz]`

---

## 🕶️ Privacy & Anonymization

*How were people, screens and documents de-identified (HIPAA Safe Harbor or equivalent, GDPR for European contributors)? Was every recording reviewed?*

`[e.g., faces blurred by a detector and reviewed by hand; blurred regions stored per frame in meta/anonymization/]`

*IRB or ethics approval, where required:* `[e.g., approval number, or not required because ...]`

---

## 🎯 Action & State Space Representation

*Describe how actions and robot states are represented in your dataset. This is crucial for understanding data compatibility and enabling effective policy learning.*

### Action Space Representation

*Note: the shipped `action` / `observation.state` must follow the Standardized Representations below (absolute Cartesian end-effector pose with quaternions for manipulators; base velocity command and measured pose for mobile bases). Use these checklists to describe any additional or source-native representations included in the dataset.*

**Primary Action Representation:**
- [ ] **Absolute Cartesian** (position/orientation relative to robot base)
- [ ] **Relative Cartesian** (delta position/orientation from current pose)
- [ ] **Base Velocity** (forward, lateral and yaw-rate commands of a mobile base)
- [ ] **Joint Space** (direct joint angle commands)
- [ ] **Other** (Please specify: `[Your Representation]`)

**Orientation Representation:**
- [ ] **Quaternions** (x, y, z, w)
- [ ] **Euler Angles** (roll, pitch, yaw)
- [ ] **Axis-Angle** (rotation vector)
- [ ] **Rotation Matrix** (3x3 matrix)
- [ ] **Other** (Please specify: `[Your Representation]`)

**Reference Frame:**
- [ ] **Robot Base Frame**
- [ ] **Tool/End-Effector Frame**
- [ ] **World/Global Frame**
- [ ] **Camera Frame**
- [ ] **Other** (Please specify: `[Your Frame]`)

**Action Dimensions:**
*List the action space dimensions and their meanings.*

**Example:**
```
action: [x, y, z, qx, qy, qz, qw, gripper]
- x, y, z: Absolute position in robot base frame (meters)
- qx, qy, qz, qw: Absolute orientation as quaternion
- gripper: Gripper opening angle (radians)
```

**Example (mobile base):**
```
action: [cmd_forward, cmd_lateral, cmd_yaw]
- cmd_forward, cmd_lateral: Commanded velocity in the robot frame (m/s)
- cmd_yaw: Commanded yaw rate (rad/s)
```

### State Space Representation

**State Information Included:**
- [ ] **Joint Positions** (all articulated joints)
- [ ] **Joint Velocities**
- [ ] **End-Effector Pose** (Cartesian position/orientation)
- [ ] **Base Pose** (position/orientation in the map frame)
- [ ] **Base Velocity** (measured)
- [ ] **IMU** (angular velocity, linear acceleration)
- [ ] **Force/Torque Readings**
- [ ] **Gripper State** (position, force, etc.)
- [ ] **Other** (Please specify: `[Your State Info]`)

**State Dimensions:**
*List the state space dimensions and their meanings.*

**Example:**
```
observation.state: [x_m, y_m, z_m, qx, qy, qz, qw, gripper]
- x_m, y_m, z_m: Measured end-effector position in the robot base frame (meters)
- qx, qy, qz, qw: Measured end-effector orientation as a quaternion
- gripper: Current gripper opening

observation.meta.joint_positions: [j1, j2, j3, j4, j5, j6, j7]
- j1-j7: Absolute joint positions for a 7-DOF arm (radians), auxiliary
```

**Example (mobile base):**
```
observation.pose: [pose_x, pose_y, pose_z, pose_qx, pose_qy, pose_qz, pose_qw]
- Measured pose in the map frame (meters, quaternion); NaN where no pose is available (e.g. elevator)

observation.meta.base_velocity: [v_forward_mps, v_lateral_mps, yaw_rate_radps]
- Measured base velocity in the robot frame
```

### 📋 Standardized Representations

*Open-H-Hospital standardizes the primary content of `action` and `observation.state` per robot type. `action` is always the command as issued and `observation.state` what was measured.*

**Manipulators:**
- **`action` / `observation.state`**: Absolute Cartesian end-effector pose with absolute quaternions
  ```
  [x_m, y_m, z_m, qx, qy, qz, qw, gripper]
  ```
  Multi-arm platforms concatenate one block per arm.

**Mobile bases:**
- **`action`**: Commanded base velocity
  ```
  [cmd_forward, cmd_lateral, cmd_yaw]
  ```
- **`observation.pose`**: Measured pose in the map frame
  ```
  [x, y, z, qx, qy, qz, qw]
  ```

*Mobile manipulators and humanoids provide both.*

**Recommended Auxiliary Fields:**
- **`observation.meta.joint_positions`**: Absolute positions for all articulated joints
  ```
  [joint_1, joint_2, ..., joint_n]
  ```
- **`observation.meta.action_source`**: Who was in control on each frame (manual / autonomous / overridden)
- **`observation.meta.base_velocity`**, **`observation.meta.executed_action`**, **`observation.meta.imu`**, **`observation.meta.safety_event`**: for mobile bases


---

## ⏱️ Data Synchronization Approach

*Describe how you achieved proper data synchronization across different sensors, cameras, and robotic systems during data collection. This is crucial for ensuring temporal alignment of all modalities in your dataset.*

**Example:** *We collect joint kinematics from our Franka Research 3 and RGB-D frames from Intel RealSense D435 cameras, all running in ROS 2 Galactic on the same workstation clocked with ROS Time. Both drivers stamp their outgoing messages’ header.stamp fields with the shared system clock, and we record /joint_states, /camera/*/image_raw, and /camera/*/camera_info in a single rosbag2 session. During export to LeRobot, each data point’s ROS header.stamp is written verbatim into the `observation.meta.host_stamp_ns` feature (`int64`, Unix-epoch nanoseconds). Offline checks show inter-sensor skew stays below ±2 ms across a 2-minute capture.*

---

## 👥 Attribution & Contact

*Please provide attribution for the dataset creators and a point of contact.*

| | |
| :--- | :--- |
| **Dataset Lead** | `[Name1, Name2, ...]` |
| **Institution** | `[Your Institution]` |
| **Contact Email** | `[email1@example.com, email2@example.com, ...]` |
| **Citation (BibTeX)** | <pre><code>@misc{[your_dataset_name_year],<br>  author = {[Your Name(s)]},<br>  title = {[Your Dataset Title]},<br>  year = {[Year]},<br>  publisher = {Open-H-Hospital},<br>  note = {[URL of your dataset]}<br>}</code></pre> |
