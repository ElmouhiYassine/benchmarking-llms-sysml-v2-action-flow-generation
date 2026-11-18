private import MOSAICO::*;
private import ScalarValues::*;

package ReversedExecutionWorkflow {
    action def ProcessRequest {
        solutionAgent : SolutionAgent;

        action collectRequest : Step {
            agent = solutionAgent;
        }
        action verifyRequest : Step {
            out attribute isValid : Boolean;
            agent = solutionAgent;
        }
        action rejectRequest : Step {
            agent = solutionAgent;
        }
        action handlePayment : Step {
            agent = solutionAgent;
        }
        action scheduleShipment : Step {
            agent = solutionAgent;
        }
        action notifyCustomer : Step {
            agent = solutionAgent;
        }

        first start then notifyCustomer;
        first notifyCustomer then parallelFork;

        fork parallelFork;
        first parallelFork then handlePayment;
        first parallelFork then scheduleShipment;

        join parallelJoin;
        first handlePayment then parallelJoin;
        first scheduleShipment then parallelJoin;
        first parallelJoin then verifyRequest;
        first verifyRequest then collectRequest;

        decide validityDecision;
        first collectRequest then validityDecision;
        first validityDecision;
            if verifyRequest.isValid then done;
            else rejectRequest;
        first rejectRequest then done;
    }
}
