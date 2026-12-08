"""实车参数文件校验；现有数值统一采用 SI 单位。"""
import json
import math
from pathlib import Path

FILE=Path(__file__).resolve().parents[1]/'autoware/real/vehicle.json'
UNITS={'length':'m','angle':'rad','velocity':'m/s','angular_velocity':'rad/s'}
RANGES={
    'wheel_base':(.05,10),'wheel_tread':(.05,5),'wheel_radius':(.01,2),
    'wheel_width':(.01,1),'vehicle_height':(.05,5),
    'front_overhang':(0,5),'rear_overhang':(0,5),'left_overhang':(0,2),'right_overhang':(0,2),
    'max_steer_angle':(.01,1.4),'max_speed':(.01,.3),'max_yaw_rate':(.01,.8)}


def validate(data):
    if not isinstance(data,dict):raise ValueError('需要 JSON 对象')
    if data.get('kinematic_model','ackermann')!='ackermann':raise ValueError('当前实车为阿克曼车型，kinematic_model 必须为 ackermann')
    if type(data.get('dimensions_verified',False)) is not bool:raise ValueError('dimensions_verified 必须为布尔值')
    if data.get('units',UNITS)!=UNITS:raise ValueError('单位必须为 m、rad、m/s、rad/s')
    result={'units':UNITS.copy(),'source':str(data.get('source','Imported vehicle configuration'))[:300]}
    result.update(kinematic_model='ackermann',dimensions_verified=data.get('dimensions_verified',False))
    verified=data.get('drawing_verified_fields',[])
    if not isinstance(verified,list) or any(key not in RANGES for key in verified):
        raise ValueError('drawing_verified_fields 必须为有效参数名列表')
    result['drawing_verified_fields']=list(dict.fromkeys(verified))
    for key,(low,high) in RANGES.items():
        value=data.get(key)
        if type(value) not in (float,int) or not math.isfinite(value) or not low<=value<=high:
            raise ValueError(f'{key} 必须在 {low}～{high} 之间，单位见参数表')
        result[key]=value
    return result


def read():return validate(json.loads(FILE.read_text(encoding='utf-8-sig')))
