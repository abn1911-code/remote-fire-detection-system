from machine import Pin, I2C, UART
import dht
import onewire
import ds18x20
import time
from i2c_lcd import I2cLcd

# ==================================================
# CONFIGURACION DE PINES
# ==================================================

DS_PIN = 15
DHT_PIN = 4

LED_PIN = 19
BUZZER_PIN = 18

SDA_PIN = 21
SCL_PIN = 22

# SIM800L - UART2
GSM_TX_PIN = 17
GSM_RX_PIN = 16
GSM_BAUDRATE = 9600

# REEMPLAZAR POR EL NUMERO DESTINO
NUMERO_DESTINO = "+573022531802"

ROW_PINS = [13, 14, 25, 26]
COL_PINS = [27, 32, 33, 23]

KEYS = [
    ["1", "2", "3", "A"],
    ["4", "5", "6", "B"],
    ["7", "8", "9", "C"],
    ["*", "0", "#", "D"]
]

# ==================================================
# UMBRALES INICIALES
# ==================================================

TEMP_ADVERTENCIA = 38.0
TEMP_ALERTA = 40.0

HUM_ADVERTENCIA = 40.0
HUM_ALERTA = 35.0

# ==================================================
# INICIALIZACION DE SALIDAS
# ==================================================

led = Pin(LED_PIN, Pin.OUT)
buzzer = Pin(BUZZER_PIN, Pin.OUT)

led.off()
buzzer.off()

# ==================================================
# INICIO DS18B20
# ==================================================

ds_bus = ds18x20.DS18X20(
    onewire.OneWire(Pin(DS_PIN))
)

roms = ds_bus.scan()

if not roms:
    raise Exception("DS18B20 no detectado en GPIO15")

# ==================================================
# INICIO DHT22
# ==================================================

sensor_dht = dht.DHT22(Pin(DHT_PIN))

# ==================================================
# INICIO LCD I2C
# ==================================================

i2c = I2C(
    0,
    scl=Pin(SCL_PIN),
    sda=Pin(SDA_PIN),
    freq=100000
)

dispositivos_i2c = i2c.scan()

if not dispositivos_i2c:
    raise Exception(
        "LCD no detectado. Revise SDA, SCL, VCC y GND."
    )

lcd = I2cLcd(
    i2c,
    dispositivos_i2c[0],
    2,
    16
)

# ==================================================
# INICIALIZACION SIM800L
# ==================================================

gsm = UART(
    2,
    baudrate=GSM_BAUDRATE,
    tx=Pin(GSM_TX_PIN),
    rx=Pin(GSM_RX_PIN)
)

gsm_ready = False

# ESPERAR RESPUESTA DEL MODULO GSM
def esperar_respuesta(texto, tiempo=3000):

    respuesta = ""
    inicio = time.ticks_ms()

    while time.ticks_diff(
        time.ticks_ms(), inicio
    ) < tiempo:

        if gsm.any():
            datos = gsm.read()

            if datos:
                respuesta += datos.decode(
                    "utf-8", "ignore"
                )

                if texto in respuesta:
                    return True, respuesta

        time.sleep_ms(50)

    return False, respuesta


# ENVIAR COMANDO AT
def comando_at(comando, respuesta="OK", tiempo=3000):

    if gsm.any():
        gsm.read()

    gsm.write(comando + "\r\n")

    return esperar_respuesta(respuesta, tiempo)


# INICIALIZAR Y COMPROBAR SIM800L
def iniciar_gsm():

    global gsm_ready

    print("Iniciando modulo SIM800L...")

    # COMPROBAR COMUNICACION
    conectado = False

    for intento in range(5):

        correcto, respuesta = comando_at("AT")

        if correcto:
            conectado = True
            break

        print("Esperando SIM800L...")
        time.sleep_ms(1000)

    if not conectado:
        print("Error: SIM800L no responde")
        return False

    # DESACTIVAR ECO
    comando_at("ATE0")

    # CONFIGURAR SMS EN MODO TEXTO
    correcto, respuesta = comando_at(
        "AT+CMGF=1"
    )

    if not correcto:
        print("Error configurando SMS")
        return False

    # CONFIGURAR JUEGO DE CARACTERES GSM
    comando_at('AT+CSCS="GSM"')

    # COMPROBAR REGISTRO EN RED
    registrado = False

    print("Buscando red celular...")

    for intento in range(30):

        correcto, respuesta = comando_at(
            "AT+CREG?",
            "OK",
            2000
        )

        if (
            ",1" in respuesta
            or ",5" in respuesta
        ):
            registrado = True
            break

        time.sleep_ms(1000)

    if registrado:
        print("SIM800L registrado en la red")
    else:
        print("Advertencia: sin registro en red")

    # EL MODULO RESPONDE, AUNQUE LA RED
    # TODAVIA NO ESTE DISPONIBLE.
    gsm_ready = True

    return True


# ==================================================
# ENVIO DE MENSAJES SMS
# ==================================================

def enviar_sms(mensaje):

    if not gsm_ready:
        print("GSM no disponible")
        return False

    print("Preparando envio SMS...")

    # SOLICITAR DESTINATARIO
    if gsm.any():
        gsm.read()

    gsm.write(
        'AT+CMGS="{}"\r\n'.format(
            NUMERO_DESTINO
        )
    )

    # ESPERAR SIMBOLO >
    correcto, respuesta = esperar_respuesta(
        ">", 5000
    )

    if not correcto:
        print("Error: no se obtuvo prompt SMS")
        return False

    # ENVIAR TEXTO Y FINALIZAR CON CTRL+Z
    gsm.write(mensaje)
    gsm.write(bytes([26]))

    # ESPERAR CONFIRMACION
    correcto, respuesta = esperar_respuesta(
        "+CMGS:", 15000
    )

    if correcto:
        # ESPERAR RESPUESTA FINAL OK
        correcto, respuesta = esperar_respuesta(
            "OK", 5000
        )

        if correcto:
            print("SMS enviado correctamente")
            return True

    print("Error enviando SMS:", respuesta)

    return False


# ==================================================
# CONFIGURACION TECLADO
# ==================================================

filas = [Pin(p, Pin.OUT) for p in ROW_PINS]

columnas = [
    Pin(p, Pin.IN, Pin.PULL_DOWN)
    for p in COL_PINS
]

for fila in filas:
    fila.value(0)

modo = None
entrada = ""

# ==================================================
# FUNCIONES DE PANTALLA
# ==================================================

def mostrar(linea1="", linea2=""):

    lcd.clear()
    lcd.move_to(0, 0)
    lcd.putstr(str(linea1)[:16])
    lcd.move_to(0, 1)
    lcd.putstr(str(linea2)[:16])


# ==================================================
# LECTURA TECLADO
# ==================================================

def leer_teclado():

    for i, fila in enumerate(filas):

        for f in filas:
            f.value(0)

        fila.value(1)
        time.sleep_ms(5)

        for j, columna in enumerate(columnas):

            if columna.value():

                tecla = KEYS[i][j]

                inicio = time.ticks_ms()

                while columna.value():

                    if time.ticks_diff(
                        time.ticks_ms(), inicio
                    ) > 1000:
                        break

                    time.sleep_ms(10)

                for f in filas:
                    f.value(0)

                return tecla

    for fila in filas:
        fila.value(0)

    return None


# ==================================================
# PROCESAMIENTO TECLAS
# ==================================================

def procesar_tecla(tecla):

    global modo, entrada
    global TEMP_ADVERTENCIA, TEMP_ALERTA
    global HUM_ADVERTENCIA, HUM_ALERTA

    print("Tecla detectada:", tecla)

    # MENU PRINCIPAL
    if modo is None:

        if tecla == "A":

            modo = "temp"
            entrada = ""

            mostrar("Umbral temp C", "Valor:")

        elif tecla == "B":

            modo = "hum"
            entrada = ""

            mostrar("Umbral hum %", "Valor:")

        elif tecla == "C":

            mostrar(
                "T adv:{:.0f} al:{:.0f}".format(
                    TEMP_ADVERTENCIA,
                    TEMP_ALERTA
                ),
                "H adv:{:.0f} al:{:.0f}".format(
                    HUM_ADVERTENCIA,
                    HUM_ALERTA
                )
            )

            time.sleep_ms(1800)

            mostrar("A:Temp B:Hum", "C:Ver umbrales")

        return

    # INTRODUCIR VALORES
    if tecla in "0123456789":

        if len(entrada) < 3:
            entrada += tecla

        mostrar(
            "Temp C" if modo == "temp" else "Hum %",
            "Valor: " + entrada
        )

    # BORRAR ULTIMO DIGITO
    elif tecla == "*":

        entrada = entrada[:-1]

        mostrar(
            "Temp C" if modo == "temp" else "Hum %",
            "Valor: " + entrada
        )

    # CANCELAR
    elif tecla == "D":

        modo = None
        entrada = ""

        mostrar("Ajuste cancelado")
        time.sleep_ms(1000)

        mostrar("A:Temp B:Hum", "C:Ver umbrales")

    # GUARDAR VALOR
    elif tecla == "#":

        if entrada == "":
            mostrar("Ingrese valor")
            time.sleep_ms(1000)
            return

        valor = float(entrada)

        if modo == "temp" and 20 <= valor <= 60:

            TEMP_ADVERTENCIA = valor
            TEMP_ALERTA = valor + 2

            mostrar(
                "Temp guardada",
                "{:.0f}/{:.0f} C".format(
                    TEMP_ADVERTENCIA,
                    TEMP_ALERTA
                )
            )

        elif modo == "hum" and 10 <= valor <= 90:

            HUM_ADVERTENCIA = valor
            HUM_ALERTA = max(5, valor - 5)

            mostrar(
                "Hum guardada",
                "{:.0f}/{:.0f} %".format(
                    HUM_ADVERTENCIA,
                    HUM_ALERTA
                )
            )

        else:
            mostrar("Valor no valido")

        time.sleep_ms(1200)

        modo = None
        entrada = ""

        mostrar("A:Temp B:Hum", "C:Ver umbrales")


# ==================================================
# EVALUAR CONDICIONES AMBIENTALES
# ==================================================

def evaluar_estado(temp, hum):

    if (
        temp >= TEMP_ALERTA
        and hum < HUM_ALERTA
    ):
        return "ALERTA"

    if (
        temp >= TEMP_ADVERTENCIA
        or hum < HUM_ADVERTENCIA
    ):
        return "ADVERTENCIA"

    return "NORMAL"


# ==================================================
# ACTUALIZAR SALIDAS
# ==================================================

def actualizar_salidas(estado):

    if estado == "ALERTA":

        led.on()
        buzzer.on()

    elif estado == "ADVERTENCIA":

        led.on()
        buzzer.off()

    else:

        led.off()
        buzzer.off()


# ==================================================
# INICIO DEL SISTEMA
# ==================================================

print("Sistema de monitoreo iniciado")
print("Temperatura: DHT22 en GPIO4")
print("DS18B20 detectado en GPIO15")

iniciar_gsm()

mostrar("Sistema iniciado", "A:Temp B:Hum")
time.sleep_ms(1500)

# GUARDAR ESTADO ANTERIOR
estado_anterior = None


# ==================================================
# BUCLE PRINCIPAL
# ==================================================

while True:

    # LEER TECLADO
    tecla = leer_teclado()

    if tecla is not None:
        procesar_tecla(tecla)

    try:

        # LEER TEMPERATURA Y HUMEDAD
        sensor_dht.measure()

        temperatura = sensor_dht.temperature()
        humedad = sensor_dht.humidity()

        # EVALUAR ESTADO
        estado = evaluar_estado(
            temperatura,
            humedad
        )

        # ACTUALIZAR LED Y BUZZER
        actualizar_salidas(estado)

        # ENVIAR SMS SOLO AL ENTRAR EN ALERTA
        if (
            estado == "ALERTA"
            and estado_anterior != "ALERTA"
        ):

            print("CONDICION DE INCENDIO DETECTADA")

            mostrar("ALERTA INCENDIO", "Enviando SMS...")

            enviado = enviar_sms(
                "ALERTA INCENDIO"
            )

            if enviado:
                print("Notificacion SMS confirmada")
            else:
                print("No se pudo enviar el SMS")

        # ACTUALIZAR ESTADO ANTERIOR
        estado_anterior = estado

        # MOSTRAR DATOS
        print("-----------------------------")
        print("Temperatura DHT22:", temperatura, "C")
        print("Humedad DHT22:", humedad, "%")
        print("Temp advertencia:", TEMP_ADVERTENCIA)
        print("Temp alerta:", TEMP_ALERTA)
        print("Hum advertencia:", HUM_ADVERTENCIA)
        print("Hum alerta:", HUM_ALERTA)
        print("Estado:", estado)

        # ACTUALIZAR LCD
        if modo is None:

            mostrar(
                "T:{:.1f}C H:{:.0f}%".format(
                    temperatura,
                    humedad
                ),
                estado
            )

    except Exception as error:

        print("Error leyendo sensores:", error)

        led.off()
        buzzer.off()

        if modo is None:
            mostrar("Error leyendo", "Sensores")

    time.sleep_ms(200)
