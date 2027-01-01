package ai.justick.mobile

import android.content.Context
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.withContext
import java.io.File
import java.io.FileOutputStream
import java.net.HttpURLConnection
import java.net.URL
import java.util.zip.ZipInputStream
import kotlin.coroutines.coroutineContext

data class ModelProgress(val label: String, val downloaded: Long, val total: Long) {
    val fraction: Float get() = if (total > 0) (downloaded.toFloat() / total).coerceIn(0f, 1f) else 0f
}

class ModelManager(context: Context) {
    private val root = File(context.filesDir, "models").apply { mkdirs() }
    val qwenFile = File(root, "Qwen3-0.6B-Q4_K_M.gguf")
    val voskDir = File(root, "vosk-model-small-ru-0.22")

    suspend fun downloadRequired(onProgress: (ModelProgress) -> Unit) {
        if (!qwenFile.exists() || qwenFile.length() < 10_000_000L) {
            download(
                "Qwen3 · модель диалога",
                "https://huggingface.co/unsloth/Qwen3-0.6B-GGUF/resolve/main/Qwen3-0.6B-Q4_K_M.gguf",
                qwenFile,
                byteArrayOf('G'.code.toByte(), 'G'.code.toByte(), 'U'.code.toByte(), 'F'.code.toByte()),
                onProgress
            )
        }
        if (!File(voskDir, "am/final.mdl").isFile) {
            val archive = File(root, "vosk-model-small-ru-0.22.zip")
            download(
                "Vosk · распознавание речи",
                "https://alphacephei.com/vosk/models/vosk-model-small-ru-0.22.zip",
                archive,
                null,
                onProgress
            )
            extractSafely(archive, root)
            archive.delete()
            check(File(voskDir, "am/final.mdl").isFile) { "Архив Vosk скачан, но модель не найдена." }
        }
    }

    private suspend fun download(
        label: String,
        url: String,
        destination: File,
        magic: ByteArray?,
        onProgress: (ModelProgress) -> Unit
    ) = withContext(Dispatchers.IO) {
        destination.parentFile?.mkdirs()
        val part = File(destination.parentFile, destination.name + ".part")
        var offset = if (part.exists()) part.length() else 0L
        val connection = (URL(url).openConnection() as HttpURLConnection).apply {
            connectTimeout = 30_000
            readTimeout = 60_000
            setRequestProperty("User-Agent", "JustickAI-Android/0.1")
            if (offset > 0) setRequestProperty("Range", "bytes=$offset-")
        }
        try {
            connection.connect()
            val code = connection.responseCode
            if (code !in 200..299) error("Сервер вернул HTTP $code")
            if (code != HttpURLConnection.HTTP_PARTIAL) offset = 0L
            val length = connection.getHeaderField("Content-Range")
                ?.substringAfterLast("/")
                ?.toLongOrNull()
                ?: (connection.contentLengthLong.takeIf { it > 0 }?.plus(offset) ?: 0L)
            connection.inputStream.use { input ->
                FileOutputStream(part, offset > 0).use { output ->
                    val buffer = ByteArray(1024 * 1024)
                    var done = offset
                    while (true) {
                        coroutineContext.ensureActive()
                        val count = input.read(buffer)
                        if (count < 0) break
                        output.write(buffer, 0, count)
                        done += count
                        onProgress(ModelProgress(label, done, length))
                    }
                }
            }
            if (length > 0 && part.length() != length) error("Загрузка неполная: ${part.length()} / $length байт. Повтори, загрузка продолжится.")
            if (magic != null) {
                val header = ByteArray(magic.size)
                part.inputStream().use { input ->
                    var read = 0
                    while (read < header.size) {
                        val n = input.read(header, read, header.size - read)
                        if (n < 0) break
                        read += n
                    }
                }
                if (!header.contentEquals(magic)) {
                    part.delete()
                    error("Файл модели имеет неверный формат (ожидался GGUF).")
                }
            }
            destination.delete()
            check(part.renameTo(destination)) { "Не удалось сохранить файл модели." }
        } finally {
            connection.disconnect()
        }
    }

    private fun extractSafely(archive: File, target: File) {
        val canonicalRoot = target.canonicalFile
        ZipInputStream(archive.inputStream().buffered()).use { zip ->
            while (true) {
                val entry = zip.nextEntry ?: break
                val output = File(target, entry.name).canonicalFile
                require(output.path.startsWith(canonicalRoot.path + File.separator)) {
                    "Архив содержит небезопасный путь."
                }
                if (entry.isDirectory) output.mkdirs() else {
                    output.parentFile?.mkdirs()
                    FileOutputStream(output).use { zip.copyTo(it) }
                }
                zip.closeEntry()
            }
        }
    }
}
