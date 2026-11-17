private import MOSAICO::*;
private import ScalarValues::*;

package ParaphrasedWorkflow {
    action def HandleRequest {
        solutionAgent : SolutionAgent;

        action collectRequest : Step {
            agent = solutionAgent;
        }
        action verifyRequest : Step {
            out attribute isValid : Boolean;
            agent = solutionAgent;
        }
        action declineRequest : Step {
            agent = solutionAgent;
        }
        action handlePayment : Step {
            agent = solutionAgent;
        }
        action scheduleShipment : Step {
            agent = solutionAgent;
        }
        action informCustomer : Step {
            agent = solutionAgent;
        }

        first start then collectRequest;
        first collectRequest then verifyRequest;

        first verifyRequest then decide validityDecision;
            if verifyRequest.isValid then parallelFork;
            else declineRequest;

        first declineRequest then done;

        fork parallelFork;
        first parallelFork then handlePayment;
        first parallelFork then scheduleShipment;

        first handlePayment then join parallelJoin;
        first scheduleShipment then parallelJoin;

        first parallelJoin then informCustomer;
        first informCustomer then done;
    }
}
