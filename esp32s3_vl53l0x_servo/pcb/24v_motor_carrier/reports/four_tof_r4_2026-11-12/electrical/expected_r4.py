"""Independent reviewed R4 expectations; do not derive from generated contract."""

def sequence(values):
    return {str(i + 1): value for i, value in enumerate(values)}

A1_ROW1 = ['3V3','3V3',None,'LCD_RST','TOF3_XSHUT','TOF4_XSHUT',
           'K1_IN_H','LCD_D2','LCD_D3','LCD_D4','LCD_D5','TOF1_SDA',None,None,
           'TOF1_SCL','TOF1_XSHUT','TOF2_SDA','TOF2_SCL','LCD_D0','LCD_D1','+5V_ESP','GND']
A1_ROW2 = ['GND',None,None,'WATER_ADC','GPIO2_K2_DRIVE','DHT11_DAT','LCD_RD','LCD_WR',
           'LCD_RS','LCD_CS',None,None,None,None,None,None,'LCD_D7','LCD_D6',None,None,'GND','GND']
EXPECTED = {
    'A1': {**{'J1.'+str(i+1): v for i,v in enumerate(A1_ROW1)},
           **{'J2.'+str(i+1): v for i,v in enumerate(A1_ROW2)}},
    'J1': sequence(['+5V_IN','GND','+24V']),
    'JP1': sequence(['+5V_IN','+5V_ESP']),
    'J2': sequence(['GND','+5V_ESP','LCD_RST','LCD_CS','LCD_RS','LCD_WR','LCD_RD',
                    'LCD_D0','LCD_D1','LCD_D2','LCD_D3','LCD_D4','LCD_D5','LCD_D6','LCD_D7',None]),
    'J3': sequence(['TOF1_VIN','GND','TOF1_SCL','TOF1_SDA',None,'TOF1_XSHUT']),
    'J4': sequence(['TOF2_VIN','GND','TOF2_SCL','TOF2_SDA']),
    'JP2': sequence(['3V3','TOF1_VIN','+5V_ESP']),
    'JP3': sequence(['3V3','TOF2_VIN','+5V_ESP']),
    'J6': sequence(['+5V_IN','GND','K1_IN_H']),
    'J7': sequence(['+5V_ESP','GND','K2_IN_L']),
    'J8': sequence(['+24V','MOTOR_SW24']),
    'J9': sequence(['MOTOR_SW24','GND']),
    'Q2': {'E':'GND','B':'Q2_BASE','C':'K2_IN_L'},
    'R1': sequence(['GPIO2_K2_DRIVE','Q2_BASE']),
    'R2': sequence(['Q2_BASE','GND']),
    'R3': sequence(['+5V_IN','K2_IN_L']),
    'D1': {'K':'MOTOR_SW24','A':'GND'},
    'J10': sequence(['3V3','DHT11_DAT','GND']),
    'J11': sequence(['WATER_ADC','3V3','GND']),
    'J12': sequence(['3V3','GND','TOF1_SCL','TOF1_SDA',None,'TOF3_XSHUT']),
    'J13': sequence(['3V3','GND','TOF2_SCL','TOF2_SDA',None,'TOF4_XSHUT']),
}
GPIO_TO_PAD = dict(zip(
    [0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,35,36,37,38,39,40,41,42,43,44,45,46,47,48],
    ['J2.14','J2.4','J2.5','J1.13','J1.4','J1.5','J1.6','J1.7','J1.12','J1.15','J1.16','J1.17','J1.18',
     'J1.19','J1.20','J1.8','J1.9','J1.10','J1.11','J2.20','J2.19','J2.18','J2.13','J2.12','J2.11',
     'J2.10','J2.9','J2.8','J2.7','J2.6','J2.2','J2.3','J2.15','J1.14','J2.17','J2.16']))
APPLICATION_GPIO = sorted([4,38,39,40,41,13,14,15,16,17,18,21,47,7,2,42,1,8,9,10,5,11,12,6])
GROUPS = {'LCD':[4,38,39,40,41,13,14,15,16,17,18,21,47], 'relays':[7,2],
          'DHT11':[42], 'water':[1], 'ToF_bus0':[8,9,10,5], 'ToF_bus1':[11,12,6]}
