
from machine import Pin, I2C, UART
import dht
import onewire
import ds18x20
import time
from i2c_lcd import I2cLcd

# ============================================================
# CONFIGURACION DE PINES
# ============================================================

DS_PIN = 15
DHT_PIN = 4

LED_PIN = 19
BUZZER_PIN = 18

SDA_PIN = 21
SCL_PIN = 22

# SIM800L - UART2
# ESP32 GPIO17 (TX) -> SIM800L RXD
# ESP32 GPIO16 (RX) <- SIM800L TXD

GSM_TX_PIN = 17
GSM_RX_PIN = 16
GSM_BAUDRATE = 9600

# Numero de destino en formato internacional
NUMERO_DESTINO = "+57XXXXXXXXXX"

ROW_PINS = [13, 14, 25, 26]
COL_PINS = [27, 32, 33, 23]

KEYS = [
    ["1", "2", "3", "A"],
    ["4", "5", "6", "B"],
    ["7", "8", "9", "C"],
    ["*", "0", "#", "D"]
]

# ============================================================
# UMBRALES INICIALES
# ============================================================

TEMP_ADVERTENCIA = 38.0
TEMP_ALERTA = 40.0

HUM_ADVERTENCIA = 40.0
HUM_ALERTA = 35.0

INTERVALO_LECTURA_MS = 2000
INTERVALO_REINTENTO_SMS_MS = 60000

# ============================================================
# INICIALIZACION DE SALIDAS
# ============================================================

led = Pin(LED_PIN, Pin.OUT)
buzzer = Pin(BUZZER_PIN, Pin.OUT)

led.off()
buzzer.off()

# ============================================================
# INICIO DS18B20
# ============================================================

ds_bus = ds18x20.DS18X20(
    onewire.OneWire(Pin(DS_PIN))
)

roms = ds_bus.scan()

if not roms:
    raise Exception("DS18B20 no detectado en GPIO15")

rom_ds18b20 = roms[0]

# ============================================================
# INICIO DHT22
# ============================================================

sensor_dht = dht.DHT22(Pin(DHT_PIN))

# ============================================================
# INICIO LCD I2C
# ============================================================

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

# ============================================================
# INICIALIZACION SIM800L
# ============================================================

gsm = UART(
    2,
    baudrate=GSM_BAUDRATE,
    tx=Pin(GSM_TX_PIN),
    rx=Pin(GSM_RX_PIN)
)

gsm_ready = False
gsm_registrado = False

# ============================================================
# RECEPCION DE RESPUESTAS AT
# ============================================================

def esperar_respuesta(textos_requeridos, tiempo=3000):

    if isinstance(textos_requeridos, str):
        textos_requeridos = [textos_requeridos]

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

                if (
                    "ERROR" in respuesta
                    or "+CMS ERROR" in respuesta
                    or "+CME ERROR" in respuesta
                ):
                    return False, respuesta

                if all(
                    texto in respuesta
                    for texto in textos_requeridos
                ):
                    return True, respuesta

        time.sleep_ms(20)

    return False, respuesta


def limpiar_buffer_gsm():

    while gsm.any():
        datos = gsm.read()

        if not datos:
            break


def comando_at(comando, respuesta="OK", tiempo=3000):

    limpiar_buffer_gsm()

    comando_bytes = (
        comando + "\r\n"
    ).encode("ascii")

    gsm.write(comando_bytes)

    return esperar_respuesta(
        respuesta,
        tiempo
    )

# ============================================================
# COMPROBAR REGISTRO EN RED MOVIL
# ============================================================

def comprobar_registro_gsm():

    global gsm_registrado

    correcto, respuesta = comando_at(
        "AT+CREG?",
        "OK",
        3000
    )

    if not correcto:
        gsm_registrado = False
        print("No fue posible consultar el registro GSM")
        return False

    # Estados:
    # 1 = registrado en red local
    # 5 = registrado en roaming

    for linea in respuesta.splitlines():

        if "+CREG:" in linea:

            try:
                datos = linea.split(":", 1)[1].strip()
                campos = datos.split(",")

                estado = int(
                    campos[1].strip()
                    if len(campos) > 1
                    else campos[0].strip()
                )

                gsm_registrado = estado in (1, 5)

                if gsm_registrado:
                    print("SIM800L registrado en la red")
                else:
                    print("SIM800L sin registro en la red")

                return gsm_registrado

            except (ValueError, IndexError):
                break

    gsm_registrado = False

    print("Respuesta CREG no reconocida:", respuesta)

    return False

# ============================================================
# INICIALIZAR SIM800L
# ============================================================

def iniciar_gsm():

    global gsm_ready
    global gsm_registrado

    print("Iniciando modulo SIM800L...")

    gsm_ready = False
    gsm_registrado = False

    conectado = False

    # Comprobar comunicacion
    for intento in range(5):

        correcto, respuesta = comando_at(
            "AT",
            "OK",
            3000
        )

        if correcto:
            conectado = True
            break

        print("Esperando respuesta del SIM800L...")
        time.sleep_ms(1000)

    if not conectado:
        print("ERROR: SIM800L no responde")
        return False

    # Desactivar eco
    correcto, respuesta = comando_at(
        "ATE0",
        "OK",
        3000
    )

    if not correcto:
        print("Advertencia: no se pudo desactivar el eco")

    # Comprobar tarjeta SIM
    correcto, respuesta = comando_at(
        "AT+CPIN?",
        "OK",
        3000
    )

    if not correcto or "READY" not in respuesta:
        print("ERROR: SIM no lista o requiere PIN")
        return False

    # Configurar SMS en modo texto
    correcto, respuesta = comando_at(
        "AT+CMGF=1",
        "OK",
        3000
    )

    if not correcto:
        print("ERROR configurando modo SMS")
        return False

    # Configurar caracteres GSM
    correcto, respuesta = comando_at(
        'AT+CSCS="GSM"',
        "OK",
        3000
    )

    if not correcto:
        print("ERROR configurando caracteres GSM")
        return False

    gsm_ready = True

    # Buscar registro en la red durante 30 segundos
    print("Buscando red celular...")

    for intento in range(30):

        if comprobar_registro_gsm():
            return True

        time.sleep_ms(1000)

    print("SIM800L responde, pero no se registro en la red")
    print("Se comprobara nuevamente antes de enviar SMS")

    # El modulo esta configurado, aunque no tenga red.
    return True

# ============================================================
# ENVIO DE MENSAJES SMS
# ============================================================

def enviar_sms(mensaje):

    if not gsm_ready:
        print("GSM no inicializado")
        return False

    # Validar numero internacional
    if (
        not NUMERO_DESTINO.startswith("+")
        or not NUMERO_DESTINO[1:].isdigit()
        or len(NUMERO_DESTINO[1:]) < 8
        or len(NUMERO_DESTINO[1:]) > 15
    ):
        print("ERROR: configure un numero E.164 valido")
        return False

    # Comprobar registro en red antes del envio
    if not comprobar_registro_gsm():
        print("SMS no enviado: SIM800L sin registro")
        return False

    print("Preparando envio SMS...")

    limpiar_buffer_gsm()

    comando = 'AT+CMGS="{}"\r\n'.format(
        NUMERO_DESTINO
    )

    gsm.write(comando.encode("ascii"))

    # Esperar prompt de entrada de mensaje
    correcto, respuesta = esperar_respuesta(
        ">",
        7000
    )

    if not correcto:
        print("ERROR: SIM800L no solicito contenido SMS")
        print(respuesta)
        return False

    # El mensaje de alerta utiliza caracteres ASCII
    try:
        mensaje_bytes = mensaje.encode("ascii")
    except UnicodeError:
        print("ERROR: el mensaje contiene caracteres no ASCII")
        return False

    # Enviar contenido y finalizar con Ctrl+Z
    gsm.write(mensaje_bytes)
    gsm.write(bytes([26]))

    # Esperar confirmacion completa.
    # Ambas respuestas pueden llegar juntas.
    correcto, respuesta = esperar_respuesta(
        ["+CMGS:", "OK"],
        20000
    )

    if correcto:
        print("SMS aceptado por el SIM800L:", respuesta)
        return True

    print("ERROR enviando SMS:", respuesta)

    return False

# ============================================================
# CONFIGURACION TECLADO
# ============================================================

filas = [
    Pin(p, Pin.OUT)
    for p in ROW_PINS
]

columnas = [
    Pin(p, Pin.IN, Pin.PULL_DOWN)
    for p in COL_PINS
]

for fila in filas:
    fila.value(0)

modo = None
entrada = ""

# ============================================================
# FUNCIONES DE PANTALLA
# ============================================================

def mostrar(linea1="", linea2=""):

    lcd.clear()

    lcd.move_to(0, 0)
    lcd.putstr(str(linea1)[:16])

    lcd.move_to(0, 1)
    lcd.putstr(str(linea2)[:16])

# ============================================================
# LECTURA TECLADO
# ============================================================

def leer_teclado():

    for i, fila in enumerate(filas):

        for f in filas:
            f.value(0)

        fila.value(1)
        time.sleep_ms(5)

        for j, columna in enumerate(columnas):

            if columna.value():

                tecla = KEYS[i][j]

                # Antirrebote
                time.sleep_ms(30)

                if not columna.value():
                    continue

                # Esperar liberacion de tecla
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

# ============================================================
# PROCESAMIENTO TECLAS
# ============================================================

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

# ============================================================
# EVALUAR CONDICIONES AMBIENTALES
# ============================================================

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

# ============================================================
# ACTUALIZAR SALIDAS
# ============================================================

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

# ============================================================
# LEER SENSORES
# ============================================================

def leer_sensores():

    # Iniciar conversion del DS18B20
    ds_bus.convert_temp()

    # Esperar conversion
    time.sleep_ms(750)

    temperatura = ds_bus.read_temp(
        rom_ds18b20
    )

    # El DHT22 proporciona la humedad relativa
    sensor_dht.measure()

    humedad = sensor_dht.humidity()

    # Validar lecturas
    if temperatura < -55 or temperatura > 125:
        raise Exception("Lectura DS18B20 fuera de rango")

    if humedad < 0 or humedad > 100:
        raise Exception("Lectura DHT22 fuera de rango")

    return temperatura, humedad

# ============================================================
# INICIO DEL SISTEMA
# ============================================================

print("Sistema de monitoreo iniciado")
print("Temperatura: DS18B20 en GPIO15")
print("Humedad: DHT22 en GPIO4")
print("SIM800L: UART2 TX17/RX16")

iniciar_gsm()

mostrar("Sistema iniciado", "A:Temp B:Hum")
time.sleep_ms(1500)

alerta_sms_confirmada = False
ultimo_intento_sms = None

ultima_lectura = time.ticks_ms()

# ============================================================
# BUCLE PRINCIPAL
# ============================================================

while True:

    # LEER TECLADO
    tecla = leer_teclado()

    if tecla is not None:
        procesar_tecla(tecla)

    # LEER SENSORES CADA 2 SEGUNDOS
    ahora = time.ticks_ms()

    if time.ticks_diff(
        ahora, ultima_lectura
    ) >= INTERVALO_LECTURA_MS:

        ultima_lectura = ahora

        try:

            temperatura, humedad = leer_sensores()

            # EVALUAR ESTADO
            estado = evaluar_estado(
                temperatura,
                humedad
            )

            # ACTUALIZAR LED Y BUZZER
            actualizar_salidas(estado)

            # REINICIAR NOTIFICACION AL SALIR DE ALERTA
            if estado != "ALERTA":

                alerta_sms_confirmada = False
                ultimo_intento_sms = None

            # ENVIAR SMS AL ENTRAR EN ALERTA
            # REINTENTAR CADA 60 SEGUNDOS SI FALLA

            if (
                estado == "ALERTA"
                and not alerta_sms_confirmada
            ):

                puede_reintentar = (
                    ultimo_intento_sms is None
                    or time.ticks_diff(
                        ahora, ultimo_intento_sms
                    ) >= INTERVALO_REINTENTO_SMS_MS
                )

                if puede_reintentar:

                    print("CONDICION DE INCENDIO DETECTADA")

                    ultimo_intento_sms = ahora

                    if modo is None:
                        mostrar(
                            "ALERTA INCENDIO",
                            "Enviando SMS..."
                        )

                    enviado = enviar_sms(
                        "ALERTA INCENDIO"
                    )

                    if enviado:

                        alerta_sms_confirmada = True

                        print("SMS aceptado por el SIM800L")

                    else:

                        print(
                            "Fallo SMS; se reintentara en 60 segundos"
                        )

            # MOSTRAR DATOS
            print("-----------------------------")
            print("Temperatura DS18B20:", temperatura, "C")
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

    time.sleep_ms(50)
