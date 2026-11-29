package st.agent.gradelab.service

import kotlinx.coroutines.flow.MutableStateFlow
import st.agent.gradelab.domain.StudentResult

sealed interface GradingState {
    data object Idle : GradingState
    data class Running(val done: Int, val total: Int, val current: String) : GradingState
    data class Finished(val results: List<StudentResult>) : GradingState
    data class Failed(val message: String) : GradingState
}

/** 进程内共享的批改状态，供界面订阅。 */
object GradingStateHolder {
    val state = MutableStateFlow<GradingState>(GradingState.Idle)
}
