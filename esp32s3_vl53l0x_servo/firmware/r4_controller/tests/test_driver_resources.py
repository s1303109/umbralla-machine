#!/usr/bin/env python3
"""Compile the actual driver ownership functions against fault-injecting host I2C.

No sensor timing/calibration emulation. Extracted function bodies are compiled verbatim.
"""
from pathlib import Path
import subprocess, tempfile
root=Path(__file__).resolve().parents[1]
source=(root/'components/vl53l0x_idf/src/vl53l0x.c').read_text()
def function(name):
 start=source.index('esp_err_t '+name+'(')
 brace=source.index('{',start);depth=1;end=brace+1
 while depth:
  depth+=(source[end]=='{')-(source[end]=='}');end+=1
 return source[start:end]
code=r'''
#include <assert.h>
#include <stdint.h>
#include <stdbool.h>
#include <stdlib.h>
#include <stdio.h>
typedef int esp_err_t;
#define ESP_OK 0
#define ESP_ERR_NO_MEM 1
#define ESP_ERR_INVALID_ARG 2
#define ESP_ERR_INVALID_STATE 3
#define VL53L0X_I2C_DEFAULT_ADDR_7BIT 0x29
#define VL53L0X_I2C_DEFAULT_FREQ_HZ 100000
#define I2C_ADDR_BIT_LEN_7 0
#define VL53L0X_MODE_NONE 0
struct bus { int dummy; };typedef struct bus *i2c_master_bus_handle_t;
struct handle {unsigned address;};typedef struct handle *i2c_master_dev_handle_t;
typedef struct {unsigned device_address,dev_addr_length,scl_speed_hz;} i2c_device_config_t;
typedef struct {i2c_master_dev_handle_t i2c_dev_handle;} dev_t;
typedef struct vl53l0x {dev_t dev;int mode;} vl53l0x_t;
typedef vl53l0x_t *vl53l0x_handle_t;
static unsigned live,adds,writes;static bool fail_alloc,fail_add,fail_write,fail_remove;
static void *test_calloc(size_t n,size_t s){if(fail_alloc){fail_alloc=false;return NULL;}return calloc(n,s);}
#define calloc test_calloc
static esp_err_t i2c_master_bus_add_device(i2c_master_bus_handle_t b,const i2c_device_config_t *c,i2c_master_dev_handle_t *out){assert(b);assert(c->scl_speed_hz==100000);adds++;if(fail_add){fail_add=false;return 9;}*out=malloc(sizeof(**out));assert(*out);(*out)->address=c->device_address;live++;return ESP_OK;}
static esp_err_t i2c_master_bus_rm_device(i2c_master_dev_handle_t h){assert(h&&live);if(fail_remove){fail_remove=false;return 9;}free(h);live--;return ESP_OK;}
static int VL53L0X_SetDeviceAddress(dev_t *d,uint8_t a){assert(d->i2c_dev_handle);assert(a==0x60);writes++;return fail_write?9:0;}
static esp_err_t vl53l0x_check_status(const char *s,int e){(void)s;return e;}
esp_err_t vl53l0x_create_at_address(vl53l0x_handle_t *,i2c_master_bus_handle_t,uint8_t);
'''
code+='\n'.join(function(n) for n in ['vl53l0x_create','vl53l0x_create_at_address','vl53l0x_set_address','vl53l0x_destroy'])
code+=r'''
int main(void){
 struct bus b={0};vl53l0x_handle_t h=NULL;unsigned tests=0;
 assert(vl53l0x_create_at_address(NULL,&b,0x29)==ESP_ERR_INVALID_ARG);assert(live==0);tests++;
 assert(vl53l0x_create_at_address(&h,&b,0x80)==ESP_ERR_INVALID_ARG);assert(!h&&live==0);tests++;
 fail_alloc=true;assert(vl53l0x_create(&h,&b)==ESP_ERR_NO_MEM);assert(!h&&live==0&&adds==0);tests++;
 fail_add=true;assert(vl53l0x_create(&h,&b)!=0);assert(!h&&live==0);tests++;
 assert(vl53l0x_create_at_address(&h,&b,0x30)==0);assert(h->dev.i2c_dev_handle->address==0x30&&live==1);assert(vl53l0x_destroy(h)==0);h=NULL;assert(live==0);tests++;
 assert(vl53l0x_create(&h,&b)==0);i2c_master_dev_handle_t old=h->dev.i2c_dev_handle;
 assert(vl53l0x_create(&h,&b)==ESP_ERR_INVALID_STATE&&h->dev.i2c_dev_handle==old&&live==1);tests++;
 fail_add=true;assert(vl53l0x_set_address(h,&b,0x30)!=0);assert(h->dev.i2c_dev_handle==old&&live==1&&writes==0);tests++;
 fail_write=true;assert(vl53l0x_set_address(h,&b,0x30)!=0);assert(h->dev.i2c_dev_handle==old&&live==1);fail_write=false;tests++;
 fail_remove=true;assert(vl53l0x_set_address(h,&b,0x30)!=0);assert(h->dev.i2c_dev_handle==old&&live==1);tests++;
 assert(vl53l0x_set_address(h,&b,0x30)==0);assert(h->dev.i2c_dev_handle!=old&&h->dev.i2c_dev_handle->address==0x30&&live==1);tests++;
 fail_remove=true;assert(vl53l0x_destroy(h)!=0&&live==1);assert(vl53l0x_destroy(h)==0);h=NULL;assert(live==0);tests++;
 assert(vl53l0x_destroy(NULL)==0);tests++;
 printf("PASS %u actual-driver resource fault scenarios; no sensor silicon emulation\n",tests);
}
'''
with tempfile.TemporaryDirectory(prefix='r4-driver-resource-') as tmp:
 p=Path(tmp);(p/'test.c').write_text(code)
 subprocess.run(['cc','-std=c11','-Wall','-Wextra','-Werror','-fsanitize=address,undefined','-g',str(p/'test.c'),'-o',str(p/'test')],check=True)
 subprocess.run([str(p/'test')],check=True)
