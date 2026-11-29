package st.agent.gradelab.domain

import android.net.Uri

data class GradeDetail(
    val item: String,
    val score: Double?,
    val note: String,
)

data class StudentResult(
    val key: String,
    val studentId: String,
    val name: String,
    val score: Double?,
    val level: String,
    val comment: String,
    val details: List<GradeDetail> = emptyList(),
    val error: String = "",
    val status: String = "",
    val flags: List<String> = emptyList(),
)

data class Submission(
    val key: String,
    val files: List<Uri>,
    val folder: Uri?,
)
