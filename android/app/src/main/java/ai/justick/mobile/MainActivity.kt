package ai.justick.mobile

import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.Job
import kotlinx.coroutines.launch

data class ChatLine(val role: String, val text: String)

class MainActivity : ComponentActivity() {
    private var pickedFileName by mutableStateOf<String?>(null)
    private var pickedFileUri by mutableStateOf<Uri?>(null)
    private val openFile = registerForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
        if (uri != null) {
            contentResolver.takePersistableUriPermission(uri, Intent.FLAG_GRANT_READ_URI_PERMISSION)
            pickedFileUri = uri
            pickedFileName = uri.lastPathSegment ?: "Прикреплённый файл"
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContent {
            MaterialTheme(colorScheme = darkColorScheme()) {
                JustickScreen(
                    openFile = { openFile.launch(arrayOf("*/*")) },
                    pickedFileName = pickedFileName,
                    onSearch = { query ->
                        startActivity(Intent(Intent.ACTION_VIEW, Uri.parse("https://www.google.com/search?q=" + Uri.encode(query))))
                    }
                )
            }
        }
    }
}

@Composable
private fun JustickScreen(
    openFile: () -> Unit,
    pickedFileName: String?,
    onSearch: (String) -> Unit
) {
    val context = LocalContext.current
    val manager = remember { ModelManager(context) }
    val prefs = remember { context.getSharedPreferences("justick", Context.MODE_PRIVATE) }
    var firstRunDone by remember { mutableStateOf(prefs.getBoolean("models_ready", false)) }
    var downloading by remember { mutableStateOf(false) }
    var progress by remember { mutableStateOf(ModelProgress("Подготовка", 0, 0)) }
    var error by remember { mutableStateOf<String?>(null) }
    var downloadJob by remember { mutableStateOf<Job?>(null) }
    var input by remember { mutableStateOf("") }
    val messages = remember { mutableStateListOf(ChatLine("assistant", "Привет! Это мобильная версия Justick AI. Сначала подготовим локальные модели.")) }
    val scope = rememberCoroutineScope()

    fun beginDownload() {
        if (downloading) return
        downloading = true
        error = null
        downloadJob = scope.launch {
            try {
                manager.downloadRequired { progress = it }
                prefs.edit().putBoolean("models_ready", true).apply()
                firstRunDone = true
            } catch (e: Exception) {
                error = e.message ?: "Не удалось загрузить модели."
            } finally {
                downloading = false
            }
        }
    }

    LaunchedEffect(Unit) {
        if (!firstRunDone) beginDownload()
    }

    Scaffold { padding ->
        Column(Modifier.fillMaxSize().padding(padding).padding(16.dp)) {
            Text("Justick AI", style = MaterialTheme.typography.headlineMedium)
            Text("Локальный помощник · Android", color = MaterialTheme.colorScheme.onSurfaceVariant)
            Spacer(Modifier.height(16.dp))

            if (!firstRunDone) {
                Card(Modifier.fillMaxWidth()) {
                    Column(Modifier.padding(16.dp)) {
                        Text("Подготовка Justick AI", style = MaterialTheme.typography.titleLarge)
                        Spacer(Modifier.height(8.dp))
                        Text("При первом запуске загружаются Qwen (~397 МБ) и модель распознавания речи Vosk (~45 МБ). Загрузка сохраняется при отмене и продолжится при следующем запуске.")
                        Spacer(Modifier.height(12.dp))
                        Text(progress.label)
                        LinearProgressIndicator(progress = { progress.fraction }, modifier = Modifier.fillMaxWidth())
                        Text(if (progress.total > 0) "${progress.downloaded / 1_000_000} / ${progress.total / 1_000_000} МБ" else "Подключение…")
                        error?.let { Text(it, color = MaterialTheme.colorScheme.error) }
                        Spacer(Modifier.height(8.dp))
                        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            Button(onClick = { if (!downloading) beginDownload() }, enabled = !downloading) { Text("Повторить") }
                            OutlinedButton(onClick = { downloadJob?.cancel(); downloading = false }) { Text("Отменить") }
                        }
                        TextButton(onClick = { downloadJob?.cancel(); downloading = false; firstRunDone = true }) {
                            Text("Продолжить без моделей")
                        }
                    }
                }
            } else {
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    OutlinedButton(onClick = openFile) { Text("＋ Файл") }
                    OutlinedButton(onClick = { onSearch(input) }, enabled = input.isNotBlank()) { Text("Поиск") }
                    OutlinedButton(onClick = { beginDownload() }) { Text("Модели") }
                }
                pickedFileName?.let { Text("Файл: $it", color = MaterialTheme.colorScheme.secondary) }
                Spacer(Modifier.height(8.dp))
                LazyColumn(Modifier.weight(1f).fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    items(messages) { line ->
                        Card(Modifier.fillMaxWidth()) {
                            Column(Modifier.padding(12.dp)) {
                                Text(if (line.role == "user") "Вы" else "Justick")
                                Text(line.text)
                            }
                        }
                    }
                }
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    OutlinedTextField(
                        value = input, onValueChange = { input = it },
                        modifier = Modifier.weight(1f),
                        placeholder = { Text("Напиши сообщение…") },
                        maxLines = 4
                    )
                    Button(onClick = {
                        val text = input.trim()
                        if (text.isNotEmpty()) {
                            messages += ChatLine("user", text)
                            messages += ChatLine("assistant", "Модели загружены. Подключение нативного llama.cpp runtime и генерации Qwen будет следующим этапом Android-порта.")
                            input = ""
                        }
                    }, enabled = input.isNotBlank()) { Text("➤") }
                }
            }
        }
    }
}
